# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Manual page: the machine's IO by hand, one row each - modeled on a
Siemens tool-change screen. Left: the action (Unclamp / Clamp, Switch
on / Switch off...); middle: what it is and where it's wired; right: a
lamp and the state it is really in (read back from LinuxCNC, never the
tap).

Outputs are the ATC valves (output numbers from Settings > ATC) and the
coolant; they need the machine on and the interpreter idle (M64/M65 and
M23/M26 are MDI). Inputs are read only.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..qt_util import connect_while
from .. import atc
from ..theme import (
    BORDER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    PLAY_GREEN,
    STATUS_HIGH,
    TEXT_COLOR,
    WIDE_BUTTON_PADDING,
)
from .message_dialog import ask_confirm, show_warning

_ACTION_WIDTH = 150
_STATE_WIDTH = 130
_ROW_HEIGHT = 56
_LAMP_SIZE = 22

_SECTION_STYLE = f"color: {TEXT_COLOR}; font-weight: 700; background: transparent;"
_ACTION_STYLE = (
    BUTTON_STYLE + WIDE_BUTTON_PADDING
    + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
)


def _lamp_style(color):
    return (
        f"background-color: {color}; border: 1px solid {BORDER}; border-radius: 3px;"
    )


class _IoRow(QFrame):
    """One IO: [action] [title / detail] [lamp] [state]. Inputs have no
    action button (the space stays, so the columns line up)."""

    def __init__(self, title, slot=None, parent=None):
        super().__init__(parent)
        self.setObjectName("ioRow")
        self.setStyleSheet(
            f"QFrame#ioRow {{ border: 1px solid {BORDER}; border-radius: 4px; }}"
        )
        self.setFixedHeight(_ROW_HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 10, 4)
        row.setSpacing(10)

        self.action = QPushButton()
        self.action.setStyleSheet(_ACTION_STYLE)
        self.action.setFixedSize(_ACTION_WIDTH, _ROW_HEIGHT - 12)
        if slot is not None:
            self.action.clicked.connect(slot)
        else:
            self.action.setVisible(False)
        policy = self.action.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.action.setSizePolicy(policy)
        row.addWidget(self.action)

        text = QVBoxLayout()
        text.setSpacing(0)
        name = QLabel(title)
        name.setStyleSheet(
            f"color: {TEXT_COLOR}; font-size: 15px; font-weight: 700; background: transparent;"
        )
        self.detail = QLabel()
        self.detail.setStyleSheet(
            f"color: {DISABLED_TEXT}; font-size: 12px; background: transparent;"
        )
        text.addWidget(name)
        text.addWidget(self.detail)
        row.addLayout(text, stretch=1)

        self.lamp = QFrame()
        self.lamp.setFixedSize(_LAMP_SIZE, _LAMP_SIZE)
        row.addWidget(self.lamp, alignment=Qt.AlignVCenter)

        self.state = QLabel()
        self.state.setFixedWidth(_STATE_WIDTH)
        row.addWidget(self.state, alignment=Qt.AlignVCenter)
        self.show_state(None, "")

    def show_state(self, on, text, alarm=False):
        """`on`: True / False, or None when unknown or not available."""
        if on is None:
            lamp, color = "transparent", DISABLED_TEXT
        elif on:
            lamp, color = (STATUS_HIGH if alarm else PLAY_GREEN), TEXT_COLOR
        else:
            lamp, color = "transparent", TEXT_COLOR
        self.lamp.setStyleSheet(_lamp_style(lamp))
        self.state.setText(text)
        self.state.setStyleSheet(
            f"color: {color}; font-size: 14px; font-weight: 600; background: transparent;"
        )


class ManualPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.bridge = None
        self._store = None
        self._machine_on = False
        self._interp_idle = True
        self._estopped = False
        self._tool_number = -1
        self._outputs = ()
        self._mist = False
        self._flood = False
        self._probe = False
        self._tls = False
        self._tls_pin = None

        root = QVBoxLayout(self)
        root.setContentsMargins(3, 3, 3, 3)
        root.setSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        root.addWidget(scroll, stretch=1)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        layout.addWidget(self._section("Limit and home switches (read only)"))
        # One row per joint, built when the bridge first reports them.
        self._limits_layout = QVBoxLayout()
        self._limits_layout.setSpacing(6)
        layout.addLayout(self._limits_layout)
        self._limit_rows = {}
        self._limits = ()

        layout.addSpacing(6)
        layout.addWidget(self._section("Tool change"))
        self._clamp = _IoRow("Spindle clamp (drawbar)", self._toggle_clamp)
        self._rack = _IoRow("Tool rack", self._toggle_rack)
        self._dedust = _IoRow("Dedust air (spindle cone)", self._toggle_dedust)
        for io in (self._clamp, self._rack, self._dedust):
            layout.addWidget(io)

        layout.addSpacing(6)
        layout.addWidget(self._section("Coolant"))
        self._mist_row = _IoRow("Mist", self._toggle_mist)
        self._flood_row = _IoRow("Flood", self._toggle_flood)
        self._mist_row.detail.setText("iocontrol.0.coolant-mist (M7 on / M9 off)")
        self._flood_row.detail.setText("iocontrol.0.coolant-flood (M8 on / M9 off)")
        layout.addWidget(self._mist_row)
        layout.addWidget(self._flood_row)

        layout.addSpacing(6)
        layout.addWidget(self._section("Inputs (read only)"))
        self._tls_row = _IoRow("Tool length sensor")
        self._probe_row = _IoRow("Probe input")
        self._estop_row = _IoRow("Emergency stop")
        self._tls_row.detail.setText("[DISPLAY] TLS_PIN")
        self._probe_row.detail.setText("motion.probe-input (3D probe or tool setter)")
        self._estop_row.detail.setText("E-stop chain")
        for io in (self._tls_row, self._probe_row, self._estop_row):
            layout.addWidget(io)
        layout.addStretch(1)
        scroll.setWidget(body)

        self._message = QLabel()
        self._message.setStyleSheet(f"color: {DISABLED_TEXT}; font-weight: 600;")
        root.addWidget(self._message)
        self._refresh()

    def _section(self, title):
        label = QLabel(title)
        label.setStyleSheet(_SECTION_STYLE)
        return label

    # -- binding -------------------------------------------------------------

    def bind(self, bridge, store):
        self.bridge = bridge
        self._store = store
        self._tls_pin = bridge.read_ini_value("DISPLAY", "TLS_PIN")
        connect_while(store.changed, self, lambda _settings: self._refresh())
        connect_while(bridge.machineOnChanged, self, lambda on: self._set("_machine_on", on))
        connect_while(bridge.interpIdleChanged, self, lambda idle: self._set("_interp_idle", idle))
        connect_while(bridge.estopChanged, self, lambda tripped: self._set("_estopped", tripped))
        connect_while(
            bridge.toolChanged, self, lambda number, _d, _z: self._set("_tool_number", number)
        )
        connect_while(
            bridge.digitalOutputsChanged, self, lambda states: self._set("_outputs", tuple(states))
        )
        bridge.coolantChanged.connect(self._on_coolant)
        connect_while(bridge.probeChanged, self, lambda on: self._set("_probe", on))
        connect_while(bridge.tlsChanged, self, lambda on: self._set("_tls", on))
        bridge.limitSwitchesChanged.connect(self._on_limits)
        self._refresh()

    def _on_limits(self, switches):
        switches = tuple(switches)
        names = tuple(row[0] for row in switches)
        if names != tuple(self._limit_rows):
            for io in self._limit_rows.values():
                io.deleteLater()
            self._limit_rows = {}
            for joint, name in enumerate(names):
                io = _IoRow(f"{name} limit / home")
                io.detail.setText(
                    f"joint.{joint}: neg-lim-sw-in, pos-lim-sw-in, home-sw-in"
                )
                self._limits_layout.addWidget(io)
                self._limit_rows[name] = io
        self._limits = switches
        self._refresh()

    def _set(self, name, value):
        if getattr(self, name) != value:
            setattr(self, name, value)
            self._refresh()

    def _on_coolant(self, mist, flood):
        if (mist, flood) != (self._mist, self._flood):
            self._mist, self._flood = mist, flood
            self._refresh()

    # -- display -------------------------------------------------------------

    def _settings(self):
        return self._store.settings if self._store is not None else atc.AtcSettings()

    def _output_on(self, index):
        return index < len(self._outputs) and bool(self._outputs[index])

    def _ready(self):
        return self.bridge is not None and self._machine_on and self._interp_idle

    def _refresh(self):
        settings = self._settings()
        ready = self._ready()

        clamp_out = settings.clamp_output
        unclamped = self._output_on(clamp_out)
        self._show_output(
            self._clamp, ready, unclamped, f"motion.digital-out-{clamp_out:02d} (M64/M65 P{clamp_out})",
            ("Clamp", "Unclamped"), ("Unclamp", "Clamped"), alarm=True,
        )

        rack_out = settings.rack_output
        self._show_output(
            self._rack, ready and settings.use_rack, self._output_on(rack_out),
            f"motion.digital-out-{rack_out:02d} (M26 out / M23 in)",
            ("Retract", "Extended"), ("Extend", "Retracted"),
            unused=not settings.use_rack,
        )

        dedust_out = settings.dedust_output
        self._show_output(
            self._dedust, ready and settings.use_dedust, self._output_on(dedust_out),
            f"motion.digital-out-{dedust_out:02d} (M64/M65 P{dedust_out})",
            ("Switch off", "Blowing"), ("Switch on", "Off"),
            unused=not settings.use_dedust,
        )

        coolant_ready = self.bridge is not None and self._machine_on
        self._show_output(self._mist_row, coolant_ready, self._mist, None,
                          ("Switch off", "Switched on"), ("Switch on", "Off"))
        self._show_output(self._flood_row, coolant_ready, self._flood, None,
                          ("Switch off", "Switched on"), ("Switch on", "Off"))

        connected = self.bridge is not None
        if connected and self._tls_pin:
            self._tls_row.detail.setText(self._tls_pin)
            self._tls_row.show_state(self._tls, "Triggered" if self._tls else "Open")
        else:
            self._tls_row.show_state(None, "Not configured")
        self._probe_row.show_state(
            self._probe if connected else None, "Triggered" if self._probe else "Open"
        )
        self._estop_row.show_state(
            self._estopped if connected else None,
            "Tripped" if self._estopped else "OK", alarm=True,
        )

        for name, low, high, home in self._limits:
            io = self._limit_rows.get(name)
            if io is None:
                continue
            hit = [label for label, on in (("Min", low), ("Max", high), ("Home", home)) if on]
            limit = bool(low or high)
            io.show_state(bool(hit) if connected else None,
                          " + ".join(hit) if hit else "Clear", alarm=limit)

        if not connected:
            note ="Not connected to LinuxCNC."
        elif not self._machine_on:
            note = "Turn the machine on to switch outputs."
        elif not self._interp_idle:
            note = "A program or MDI command is running - tool change outputs are locked."
        else:
            note = ""
        self._message.setText(note)

    @staticmethod
    def _show_output(io, enabled, on, detail, when_on, when_off, alarm=False, unused=False):
        action, state = when_on if on else when_off
        if detail is not None:
            io.detail.setText(detail + (" - not used (Settings > ATC)" if unused else ""))
        io.action.setText(action)
        io.action.setEnabled(enabled)
        io.show_state(None if unused else on, state, alarm=alarm)

    # -- actions -------------------------------------------------------------

    def _can_command(self, title, need_idle=True):
        if self.bridge is None or not self._machine_on:
            show_warning(self, title, "Turn the machine on first.")
            return False
        if need_idle and not self._interp_idle:
            show_warning(self, title, "Wait until the program or MDI command has finished.")
            return False
        return True

    def _toggle_clamp(self):
        index = self._settings().clamp_output
        unclamp = not self._output_on(index)
        if not self._can_command("Spindle Clamp"):
            return
        if unclamp:
            holding = self._tool_number is not None and self._tool_number > 0
            text = (
                f"T{self._tool_number} is in the spindle - it drops out when the "
                "drawbar opens. Hold it first." if holding
                else "Open the drawbar?"
            )
            if not ask_confirm(self, "Unclamp", text, confirm="Unclamp",
                               cancel="Cancel", destructive=True):
                return
        self.bridge.set_digital_output(index, unclamp)

    def _toggle_rack(self):
        settings = self._settings()
        if not settings.use_rack or not self._can_command("Tool Rack"):
            return
        extended = self._output_on(settings.rack_output)
        if self.bridge.is_simulated:  # no interpreter to run the remaps
            self.bridge.set_digital_output(settings.rack_output, not extended)
        else:
            self.bridge.mdi("M23" if extended else "M26")

    def _toggle_dedust(self):
        settings = self._settings()
        if settings.use_dedust and self._can_command("Dedust Air"):
            index = settings.dedust_output
            self.bridge.set_digital_output(index, not self._output_on(index))

    def _toggle_mist(self):
        if self._can_command("Mist", need_idle=False):
            self.bridge.set_mist(not self._mist)

    def _toggle_flood(self):
        if self._can_command("Flood", need_idle=False):
            self.bridge.set_flood(not self._flood)

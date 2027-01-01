# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from ..qt_util import connect_while
from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    PANEL_BG,
    PLAY_GREEN,
    SECTION_HEADER_STYLE,
    STATUS_HIGH,
    STATUS_MID,
    STOP_RED,
    TEXT_COLOR,
)
from ..tool_actions import run_tls
from .main_action_button import MainActionButton
from .hal_hint_filter import tag as hal_tag

# Same monospaced/tabular-style stack as the DRO's numeric readouts (see
# dro.py's EditableAxisValue) - T/F/S share that look so tool/feed/speed
# reads as "real machine numbers" the same way the position readout does.
_TFS_FONT_FAMILY = "'Consolas', 'DejaVu Sans Mono', monospace"

# Spindle RPM set box: range and starting value.
_SPINDLE_RPM_MAX = 60000
_SPINDLE_RPM_DEFAULT = 1000

# Spindle load bar color bands (percent): normal / high / overload.
_LOAD_HIGH = 70
_LOAD_OVER = 90

# Spindle direction, as bridge.spindleDirectionChanged reports it:
# -1 = CCW (M4), 0 = stopped (M5), 1 = CW (M3).
_SPINDLE_DIRECTION_LABELS = {-1: "CCW", 0: "", 1: "CW"}

# (label, icon file, active color) for each Main button, in display order -
# each button's "active" state fills with its own semantic color (red for
# the always-reachable E-Stop, accent blue for Reset/power and for coolant
# that's on) instead of every button sharing the same active color; the
# hover shade is derived from this at runtime.
_MAIN_BUTTONS = [
    ("E-Stop", "estop.svg", STOP_RED),
    ("Reset", "reset.svg", ACCENT),
    ("Flood", "flood.svg", ACCENT),
    ("Mist", "mist.svg", ACCENT),
    ("TLS", "tls.svg", ACCENT),
    # ATC rack valve - see _toggle_valve.
    ("Rack", "atc.svg", ACCENT),
]


class FixedSideWidget(QFrame):
    """Bottom fixed sections: Spindle, Offset, Main."""

    # Emitted when Reset is clicked while E-Stop isn't engaged - Reset is
    # disabled in that state (see _on_estop_changed), but the signal still
    # exists so a stray click (or anything re-enabling the button) has
    # somewhere to report the rejection to, rather than just silently
    # no-op'ing. Carries the user-facing message to surface.
    resetBlocked = Signal(str)

    # Every section (Spindle, Offset, Main) is the same size and lays its
    # contents out in the same 3x3 button grid, whether or not it's
    # actually using all 9 cells yet - so they read as one consistent
    # row of panels instead of Main looking different from the still-
    # placeholder Spindle/Offset.
    _SECTION_SIZE = (270, 270)
    # Feed / Speed grows up to this, then the three sections sit together
    # in the middle: on a wide window its sliders ran 870 px and more,
    # long to drag and far from their values (operator's choice: capped
    # and centred rather than a fourth section or two slider columns).
    TFS_MAX_WIDTH = 560
    _SECTION_GRID_SIZE = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {APP_BG};")
        self.bridge = None
        self._buttons = {}
        self._estopped = True
        self._machine_on = False
        self._feed_unit = "mm/min"
        self._spindle_direction = 0
        self._mist_on = False
        self._flood_on = False
        # Dust air / rack valves: motion.digital-out numbers and use flags
        # come from the shared ATC settings (set_atc_settings).
        self._atc_store = None
        # The TLS button's sensor settings (set_tls_settings).
        self._tls_store = None
        self._outputs = ()
        self._max_velocity_limit = 0.0

        root = QGridLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setHorizontalSpacing(6)

        # Spindle and Main keep a fixed width; Feed / Speed (sliders) takes
        # the width left, up to TFS_MAX_WIDTH. Beyond that the empty
        # columns either side share the rest, so the group stays centred.
        spindle = self._build_spindle_section()
        main = self._build_main_section()
        for section in (spindle, main):
            section.setFixedWidth(self._SECTION_SIZE[0])
        self._tfs_section = self._build_tfs_section()
        self._tfs_section.setMaximumWidth(self.TFS_MAX_WIDTH)
        root.addWidget(spindle, 0, 1)
        root.addWidget(self._tfs_section, 0, 2)
        root.addWidget(main, 0, 3)
        # Feed / Speed first (a large stretch), the side columns only once
        # it is at its maximum.
        root.setColumnStretch(0, 1)
        root.setColumnStretch(2, 1000)
        root.setColumnStretch(4, 1)

        # Fixed height (matching the sections' own fixed 260px, plus this
        # layout's own margins) so this whole panel never grows or
        # shrinks - e.g. when the on-screen keyboard beside it is
        # hidden/shown and the row it shares with the keyboard changes
        # height, that freed/reclaimed space should go entirely to
        # stackside.py's panel above, not partially eat into this one.
        margins = root.contentsMargins()
        self.setFixedHeight(self._SECTION_SIZE[1] + margins.top() + margins.bottom())

    def _build_section_frame(self, title):
        section = QFrame()
        section.setStyleSheet(f"background-color: {PANEL_BG}")
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QLabel(title)
        header.setStyleSheet(SECTION_HEADER_STYLE)
        layout.addWidget(header)

        # Every section's body is the same NxN button grid (empty cells
        # just stay blank until that section has a real button for them)
        # rather than each section improvising its own layout shape.
        grid = QGridLayout()
        grid.setContentsMargins(8, 4, 8, 4)
        grid.setSpacing(8)
        n = self._SECTION_GRID_SIZE
        for row in range(n):
            grid.setRowStretch(row, 1)
        for col in range(n):
            grid.setColumnStretch(col, 1)
        layout.addLayout(grid, stretch=1)

        return section, grid

    def _build_spindle_section(self):
        # Rows: REV / STOP / FWD, then actual RPM | "SPINDLE RPM" | set RPM,
        # then the load bar. Spans the whole grid body like Feed / Speed.
        section, grid = self._build_section_frame("Spindle")

        body = QVBoxLayout()
        body.setSpacing(10)
        caption_style = f"color: {TEXT_COLOR}; font-weight: 700; font-size: 11px;"
        box_style = (
            f"color: {TEXT_COLOR}; background-color: {APP_BG}; border: 1px solid {BORDER}; "
            f"border-radius: 4px; padding: 2px 6px; font-weight: 700; font-size: 16px; "
            f"font-family: {_TFS_FONT_FAMILY};"
        )

        rpm_row = QHBoxLayout()
        rpm_row.setSpacing(6)
        self._spindle_actual_label = QLabel("--")
        self._spindle_actual_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._spindle_actual_label.setStyleSheet(box_style)
        self._spindle_actual_label.setFixedHeight(32)
        self._spindle_actual_label.setToolTip("Actual spindle speed (rpm)")
        rpm_row.addWidget(self._spindle_actual_label, stretch=1)

        rpm_caption = QLabel("SPINDLE\nRPM")
        rpm_caption.setAlignment(Qt.AlignCenter)
        rpm_caption.setStyleSheet(caption_style)
        rpm_row.addWidget(rpm_caption)

        self._spindle_rpm_input = QSpinBox()
        self._spindle_rpm_input.setRange(0, _SPINDLE_RPM_MAX)
        self._spindle_rpm_input.setValue(_SPINDLE_RPM_DEFAULT)
        self._spindle_rpm_input.setButtonSymbols(QSpinBox.NoButtons)
        self._spindle_rpm_input.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._spindle_rpm_input.setFixedHeight(32)
        self._spindle_rpm_input.setToolTip("Spindle speed FWD / REV run at (rpm)")
        self._spindle_rpm_input.setStyleSheet(f"QSpinBox {{ {box_style} }}")
        rpm_row.addWidget(self._spindle_rpm_input, stretch=1)

        direction_row = QHBoxLayout()
        direction_row.setSpacing(6)
        self._spindle_rev_btn = self._spindle_button("REV", -1)
        self._spindle_stop_btn = self._spindle_button("STOP", 0)
        self._spindle_fwd_btn = self._spindle_button("FWD", 1)
        for btn in (self._spindle_rev_btn, self._spindle_stop_btn, self._spindle_fwd_btn):
            direction_row.addWidget(btn)

        # Last row: blows the spindle cone (the ATC's dedust valve).
        self._dust_air_btn = MainActionButton("Dust air", "dust_air.svg", active_color=ACCENT)
        self._dust_air_btn.clicked.connect(lambda: self._toggle_valve("dedust_output"))
        dust_row = QHBoxLayout()
        dust_row.addWidget(self._dust_air_btn)
        dust_row.addStretch(1)

        # Thin bar like the viewport's Job Progress, caption and percent above.
        load_row = QVBoxLayout()
        load_row.setSpacing(4)
        load_header = QHBoxLayout()
        load_caption = QLabel("SPINDLE LOAD")
        load_caption.setStyleSheet(caption_style)
        load_header.addWidget(load_caption)
        load_header.addStretch(1)
        self._spindle_load_label = QLabel("-- %")
        self._spindle_load_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 700; font-size: 14px;"
        )
        load_header.addWidget(self._spindle_load_label)
        load_row.addLayout(load_header)

        self._spindle_load_bar = QProgressBar()
        self._spindle_load_bar.setRange(0, 100)
        self._spindle_load_bar.setTextVisible(False)
        self._spindle_load_bar.setFixedHeight(3)
        load_tip = "Spindle load (needs [DISPLAY] SPINDLE_LOAD_PIN)"
        self._spindle_load_bar.setToolTip(load_tip)
        self._spindle_load_label.setToolTip(load_tip)
        load_row.addWidget(self._spindle_load_bar)
        self._load_band = None
        self._set_spindle_load(-1.0)

        body.addLayout(direction_row)
        body.addLayout(rpm_row)
        body.addLayout(load_row)
        body.addStretch(1)
        body.addLayout(dust_row)
        grid.addLayout(body, 0, 0, self._SECTION_GRID_SIZE, self._SECTION_GRID_SIZE)
        return section

    def _spindle_button(self, text, direction):
        # Same icon-over-text button as Main's E-Stop; FWD/REV fill green
        # while the spindle turns that way (see _on_spindle_direction_changed).
        icons = {-1: "spindle_rev.svg", 0: "spindle_stop.svg", 1: "spindle_fwd.svg"}
        btn = MainActionButton(text, icons[direction], active_color=PLAY_GREEN)
        tooltips = {-1: "Spindle reverse (M4)", 0: "Spindle stop (M5)", 1: "Spindle forward (M3)"}
        btn.setToolTip(tooltips[direction])
        hal_tag(btn, {-1: "spindle_rev", 0: "spindle_stop", 1: "spindle_fwd"}[direction])
        btn.clicked.connect(lambda: self._command_spindle(direction))
        return btn

    def _build_tfs_section(self):
        # Replaces the old "Offset" placeholder - a compact Tool/Feed/
        # Speed readout (matching a real pendant's T/F/S panel) with live
        # feed/spindle override sliders. Spans the whole 3x3 grid body
        # (like _build_placeholder_section's label) rather than using
        # individual grid cells - the row layout here doesn't map onto a
        # 3x3 button grid the way Main's buttons do.
        section, grid = self._build_section_frame("Feed / Speed")

        body = QVBoxLayout()
        body.setSpacing(8)

        tfs_style = (
            f"color: {TEXT_COLOR}; font-weight: 700; font-size: 20px; "
            f"font-family: {_TFS_FONT_FAMILY};"
        )
        # Smaller, non-bold companion style for the unit suffix
        # (mm/min, rpm) and the override percentage - both read as
        # secondary detail next to the big DRO-style value/number.
        tfs_small_style = f"color: {TEXT_COLOR}; font-size: 12px;"

        self._tool_label = QLabel("T --")
        self._tool_label.setStyleSheet(tfs_style)
        body.addWidget(self._tool_label)

        self._feed_value_label = QLabel("F 0")
        self._feed_value_label.setStyleSheet(tfs_style)
        self._feed_unit_label = QLabel("mm/min")
        self._feed_unit_label.setStyleSheet(tfs_small_style)
        self._feed_override_label = QLabel("100%")
        self._feed_override_label.setStyleSheet(tfs_small_style)

        feed_row = QHBoxLayout()
        feed_row.setContentsMargins(0, 0, 0, 0)
        feed_row.setSpacing(6)
        feed_row.addWidget(self._feed_value_label)
        feed_row.addWidget(self._feed_unit_label)
        feed_row.addStretch(1)
        feed_row.addWidget(self._feed_override_label)
        body.addLayout(feed_row)

        self._feed_override_slider = QSlider(Qt.Horizontal)
        self._feed_override_slider.setRange(0, 200)
        hal_tag(self._feed_override_slider, "feed_override")
        self._feed_override_slider.setValue(100)
        self._feed_override_slider.setFixedHeight(18)
        body.addWidget(self._feed_override_slider)

        self._speed_value_label = QLabel("S 0")
        self._speed_value_label.setStyleSheet(tfs_style)
        self._speed_unit_label = QLabel("rpm")
        self._speed_unit_label.setStyleSheet(tfs_small_style)
        self._speed_override_label = QLabel("100%")
        self._speed_override_label.setStyleSheet(tfs_small_style)

        speed_row = QHBoxLayout()
        speed_row.setContentsMargins(0, 0, 0, 0)
        speed_row.setSpacing(6)
        speed_row.addWidget(self._speed_value_label)
        speed_row.addWidget(self._speed_unit_label)
        speed_row.addStretch(1)
        speed_row.addWidget(self._speed_override_label)
        body.addLayout(speed_row)

        self._speed_override_slider = QSlider(Qt.Horizontal)
        self._speed_override_slider.setRange(0, 200)
        hal_tag(self._speed_override_slider, "spindle_override")
        self._speed_override_slider.setValue(100)
        self._speed_override_slider.setFixedHeight(18)
        body.addWidget(self._speed_override_slider)

        # Max velocity: caps every move, rapids included. Shown per minute
        # like the feed; the slider is a percent of the ini maximum.
        self._velocity_value_label = QLabel("V 0")
        self._velocity_value_label.setStyleSheet(tfs_style)
        self._velocity_unit_label = QLabel("mm/min")
        self._velocity_unit_label.setStyleSheet(tfs_small_style)
        self._velocity_percent_label = QLabel("100%")
        self._velocity_percent_label.setStyleSheet(tfs_small_style)

        velocity_row = QHBoxLayout()
        velocity_row.setContentsMargins(0, 0, 0, 0)
        velocity_row.setSpacing(6)
        velocity_row.addWidget(self._velocity_value_label)
        velocity_row.addWidget(self._velocity_unit_label)
        velocity_row.addStretch(1)
        velocity_row.addWidget(self._velocity_percent_label)
        body.addLayout(velocity_row)

        self._velocity_slider = QSlider(Qt.Horizontal)
        self._velocity_slider.setRange(0, 100)
        self._velocity_slider.setValue(100)
        self._velocity_slider.setFixedHeight(18)
        self._velocity_slider.setToolTip("Max velocity - limits every move, rapids included")
        body.addWidget(self._velocity_slider)

        body.addStretch(1)
        grid.addLayout(body, 0, 0, self._SECTION_GRID_SIZE, self._SECTION_GRID_SIZE)

        return section

    def _build_main_section(self):
        section, grid = self._build_section_frame("Main")

        n = self._SECTION_GRID_SIZE
        for i, (label, icon_name, active_color) in enumerate(_MAIN_BUTTONS):
            btn = MainActionButton(label, icon_name, active_color=active_color)
            grid.addWidget(btn, i // n, i % n)
            self._buttons[label] = btn

        return section

    def bind(self, bridge):
        """Wire the spindle/offset/E-Stop/reset/feed buttons to a LinuxCNCBridge."""
        self.bridge = bridge

        self._buttons["E-Stop"].clicked.connect(self._toggle_estop)
        self._buttons["Reset"].clicked.connect(self._toggle_power)
        # Toggle from the machine's reported state, so a coolant M7/M8/M9
        # from a program or MDI keeps the buttons in step.
        self._buttons["Flood"].clicked.connect(lambda: bridge.set_flood(not self._flood_on))
        self._buttons["Mist"].clicked.connect(lambda: bridge.set_mist(not self._mist_on))
        # Tooltips name the G-code doing the same job, so an operator can
        # put it in a program or type it in MDI.
        self._buttons["Flood"].setToolTip("Flood coolant on (M8) / off (M9)")
        self._buttons["Mist"].setToolTip("Mist coolant on (M7) / off (M9)")
        for label, key in (("E-Stop", "estop"), ("Reset", "power"), ("Flood", "flood"), ("Mist", "mist")):
            hal_tag(self._buttons[label], key)
        self._buttons["TLS"].setToolTip(
            "Measure the tool length on the tool length sensor "
            "(o<lyemna_tls> call [0])"
        )
        self._buttons["TLS"].clicked.connect(lambda: run_tls(bridge, self, self._tls_store))
        self._buttons["Rack"].clicked.connect(self._toggle_rack)
        bridge.digitalOutputsChanged.connect(self._on_outputs)

        bridge.estopChanged.connect(self._on_estop_changed)
        bridge.machineOnChanged.connect(self._on_machine_on_changed)
        bridge.coolantChanged.connect(self._on_coolant_changed)

        bridge.toolChanged.connect(self._on_tool_changed)
        bridge.feedChanged.connect(self._on_feed_changed)
        bridge.speedChanged.connect(self._on_speed_changed)
        bridge.spindleDirectionChanged.connect(self._on_spindle_direction_changed)
        bridge.spindleFeedbackChanged.connect(self._on_spindle_feedback)
        self._spindle_rpm_input.editingFinished.connect(self._on_spindle_rpm_edited)
        bridge.unitsChanged.connect(self._on_units_changed)
        self._feed_override_slider.valueChanged.connect(self._on_feed_override_dragged)
        self._speed_override_slider.valueChanged.connect(self._on_speed_override_dragged)
        bridge.maxVelocityChanged.connect(self._on_max_velocity_changed)
        self._velocity_slider.valueChanged.connect(self._on_velocity_dragged)

    def _toggle_estop(self):
        # Like AXIS's ESTOP button: tripped -> reset, ok -> trip. Always
        # reachable regardless of current power state.
        if self._estopped:
            self.bridge.estop_reset()
        else:
            self.bridge.estop()

    def _toggle_power(self):
        # Reset can't do anything while E-Stop is still engaged/tripped -
        # it has to be released first, matching a real controller where
        # Reset/power-on is refused until the fault is cleared. The button
        # is also disabled in this state (see _on_estop_changed), so this
        # only fires from a stray/racing click.
        if self._estopped:
            self.resetBlocked.emit(
                "Reset blocked: release E-Stop before resetting the machine."
            )
            return

        # Like AXIS's ON button: off -> on (also clears a trip, same as
        # bridge.machine_on() does), on -> off.
        if self._machine_on:
            self.bridge.machine_off()
        else:
            self.bridge.machine_on()

    def _on_estop_changed(self, tripped):
        self._estopped = tripped
        # Reversed from the usual "active = currently happening" mapping:
        # the button shows its red "active" fill while it's SAFE to hit
        # (not tripped yet) - a panic-button convention where the button
        # stays red/ready until pressed, then goes neutral once tripped.
        self._buttons["E-Stop"].set_state("idle" if tripped else "active")

        # Reset only makes sense once E-Stop has been released - grayed
        # out and unclickable while still tripped (see _toggle_power's
        # matching guard for a stray/racing click).
        self._update_reset_state()

    def _on_machine_on_changed(self, on):
        self._machine_on = on
        self._update_reset_state()
        self._refresh_valves()

    # -- ATC valves: dust air (spindle) and rack (main) ----------------------

    def set_tls_settings(self, store):
        """The shared TlsSettingsStore the TLS button measures with."""
        self._tls_store = store

    def set_atc_settings(self, store):
        """Output numbers and on/off of the dust air and rack valves
        (`store`: the shared AtcSettingsStore)."""
        self._atc_store = store
        connect_while(store.changed, self, lambda _settings: self._refresh_valves())
        self._refresh_valves()

    def _valve_buttons(self):
        # (settings output key, use flag, button, tooltip). "{p}" is the
        # valve's motion.digital-out number, filled from the ATC settings.
        return (
            ("dedust_output", "use_dedust", self._dust_air_btn,
             "Blow air on the spindle cone (dedust valve): on (M64 P{p}) / off (M65 P{p})"),
            ("rack_output", "use_rack", self._buttons["Rack"],
             "Open the tool rack (M26) / close it (M23)"),
        )

    def _output_on(self, index):
        return index < len(self._outputs) and bool(self._outputs[index])

    def _on_outputs(self, states):
        self._outputs = tuple(states)
        self._refresh_valves()

    def _refresh_valves(self):
        settings = self._atc_store.settings if self._atc_store is not None else None
        for key, use, btn, tip in self._valve_buttons():
            output = getattr(settings, key, None) if settings is not None else None
            tip = tip.replace("{p}", str(output) if isinstance(output, int) else "n")
            if settings is None or not getattr(settings, use):
                btn.set_state("disabled")
                btn.setToolTip(f"{tip} - not used (Settings > ATC)")
            elif not (self.bridge is not None and self._machine_on):
                btn.set_state("disabled")
                btn.setToolTip(f"{tip} - turn the machine on first")
            else:
                btn.set_state("active" if self._output_on(getattr(settings, key)) else "idle")
                btn.setToolTip(tip)

    def _toggle_valve(self, key):
        if self.bridge is None or self._atc_store is None or not self._machine_on:
            return
        index = getattr(self._atc_store.settings, key)
        self.bridge.set_digital_output(index, not self._output_on(index))

    def _toggle_rack(self):
        # One button for both: M26 opens the rack (out), M23 closes it (in)
        # - the same remaps a program uses, so the rack wait applies too.
        # The in-process simulation has no interpreter to run them.
        if self.bridge is None or self._atc_store is None or not self._machine_on:
            return
        if self.bridge.is_simulated:
            self._toggle_valve("rack_output")
            return
        rack_out = self._output_on(self._atc_store.settings.rack_output)
        self.bridge.mdi("M23" if rack_out else "M26")

    def _update_reset_state(self):
        if self._estopped:
            self._buttons["Reset"].set_state("disabled")
        else:
            self._buttons["Reset"].set_state("active" if self._machine_on else "idle")

    def _on_tool_changed(self, tool_id, diameter, zoffset):
        # LinuxCNC's tool table has no name/description field - labeled
        # by id alone (e.g. "T12"), matching what AXIS/gmoccapy do when a
        # tool has no comment text either. 0 (T0) or -1 means an empty spindle.
        if tool_id <= 0:
            self._tool_label.setText("T --")
        else:
            self._tool_label.setText(f"T{tool_id}   D{diameter:.4f}   L{zoffset:.4f}")

    def _on_feed_changed(self, feed, override):
        self._feed_value_label.setText(f"F {feed:g}")
        self._feed_unit_label.setText(self._feed_unit)
        self._feed_override_label.setText(f"{round(override * 100)}%")
        self._set_slider_value(self._feed_override_slider, round(override * 100))

    def _on_speed_changed(self, speed, override, spindle_on):
        self._speed_value_label.setText(f"S {speed:g}")
        self._speed_override_label.setText(f"{round(override * 100)}%")
        self._set_slider_value(self._speed_override_slider, round(override * 100))
        self._follow_commanded_rpm(speed, spindle_on)

    def _follow_commanded_rpm(self, speed, spindle_on):
        # While the spindle turns, the set box shows the speed it was told
        # (the program's S, a pendant or MDI M3), so STOP then FWD restarts
        # at that speed rather than at a stale typed value. Not while the
        # operator is typing in it: their edit wins when they finish.
        box = self._spindle_rpm_input
        if not spindle_on or box.hasFocus():
            return
        rpm = max(box.minimum(), min(box.maximum(), round(speed)))
        if rpm > 0 and rpm != box.value():
            # setValue doesn't emit editingFinished, so this can't send a
            # new M3 back to the machine.
            box.setValue(rpm)

    def _on_units_changed(self, unit):
        # unit is "mm"/"in"/"cm" (see linuxcnc_bridge.py's _UNITS_BY_CANON)
        # - a feed rate is always per-minute, so this is just that unit
        # with "/min" appended rather than a separate lookup table.
        self._feed_unit = f"{unit}/min"
        self._feed_unit_label.setText(self._feed_unit)
        self._velocity_unit_label.setText(self._feed_unit)

    def _on_spindle_direction_changed(self, direction):
        self._tool_label.setToolTip(_SPINDLE_DIRECTION_LABELS.get(direction, ""))
        if direction == self._spindle_direction:
            return
        self._spindle_direction = direction
        for btn, btn_direction in (
            (self._spindle_rev_btn, -1), (self._spindle_fwd_btn, 1),
        ):
            btn.set_state("active" if direction == btn_direction else "idle")

    def _on_coolant_changed(self, mist, flood):
        if (mist, flood) == (self._mist_on, self._flood_on):
            return
        self._mist_on, self._flood_on = mist, flood
        self._buttons["Mist"].set_state("active" if mist else "idle")
        self._buttons["Flood"].set_state("active" if flood else "idle")

    def _command_spindle(self, direction):
        if self.bridge is None:
            return
        if direction == 0:
            self.bridge.mdi("M5")
            return
        rpm = self._spindle_rpm_input.value()
        self.bridge.mdi(f"{'M3' if direction > 0 else 'M4'} S{rpm}")

    def _on_spindle_rpm_edited(self):
        # A new speed typed while the spindle runs takes effect right away,
        # in the direction it's already turning.
        if self._spindle_direction:
            self._command_spindle(self._spindle_direction)

    def _on_spindle_feedback(self, actual_rpm, load_percent):
        self._spindle_actual_label.setText(
            f"{actual_rpm:.0f}" if actual_rpm >= 0 else "--"
        )
        self._set_spindle_load(load_percent)

    def _set_spindle_load(self, percent):
        bar = self._spindle_load_bar
        if percent < 0:
            bar.setValue(0)
            self._spindle_load_label.setText("-- %")
            band = "unknown"
        else:
            bar.setValue(min(100, round(percent)))
            self._spindle_load_label.setText(f"{percent:.0f} %")
            band = "over" if percent >= _LOAD_OVER else "high" if percent >= _LOAD_HIGH else "ok"
        if band == self._load_band:
            return
        self._load_band = band
        # Accent like Job Progress normally; warning colors when high.
        chunk = {"high": STATUS_MID, "over": STATUS_HIGH}.get(band, ACCENT)
        bar.setStyleSheet(
            f"QProgressBar {{ background-color: {BORDER}; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background-color: {chunk}; border-radius: 3px; }}"
        )

    def _set_slider_value(self, slider, value):
        # Mirrors machine_panel.py's jog-feed slider pattern: block the
        # slider's own valueChanged while applying a bridge-driven update,
        # so echoing the bridge's current override back onto the slider
        # doesn't immediately fire _on_feed_override_dragged/
        # _on_speed_override_dragged and re-send that same value back out
        # as a command.
        if slider.value() != value:
            slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(False)

    def _on_feed_override_dragged(self, value):
        if self.bridge is not None:
            self.bridge.set_feed_override(value / 100.0)

    def _on_speed_override_dragged(self, value):
        if self.bridge is not None:
            self.bridge.set_spindle_override(value / 100.0)

    def _on_max_velocity_changed(self, velocity, limit):
        # Both in machine units per second.
        self._max_velocity_limit = limit
        self._velocity_value_label.setText(f"V {velocity * 60:.0f}")
        percent = round(100 * velocity / limit) if limit > 0 else 100
        self._velocity_percent_label.setText(f"{percent}%")
        self._set_slider_value(self._velocity_slider, percent)

    def _on_velocity_dragged(self, value):
        if self.bridge is not None and self._max_velocity_limit > 0:
            self.bridge.set_max_velocity(self._max_velocity_limit * value / 100.0)

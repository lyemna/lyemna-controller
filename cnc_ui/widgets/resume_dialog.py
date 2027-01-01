# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Start from line review: shown when Play is pressed with Start from line
armed. It shows what the program has set up by the start line (tool,
spindle, feed, coolant, units, workspace, tool length, start position)
next to the machine now, the problems that stop the start, and the resume
sequence that will be sent first (resume.py). Nothing moves until the
operator presses Start."""

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .. import resume
from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    START_LINE_ORANGE,
    STATUS_HIGH,
    TEXT_COLOR,
)
from .gcode_editor import GcodeEditor
from .message_dialog import FramelessDialog, dialog_button, title_label

_WIDTH = 760
_STEP_SIZE = 36
_SEQUENCE_HEIGHT = 190
_SPIN_STYLE = (
    f"QDoubleSpinBox {{ background-color: {APP_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 2px 6px; font-size: 15px; }}"
)
_CAUTION = (
    "Starting from a line skips everything before it. Check the tool, the stock "
    "and the machine state below, and the moves that will be sent before the "
    "program runs from the line."
)
_SPINDLE_NAMES = {1: "CW (M3)", -1: "CCW (M4)", 0: "Off (M5)"}


def _label(text, color=TEXT_COLOR, bold=False, wrap=False):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)  # file content is never rich text
    label.setWordWrap(wrap)
    label.setStyleSheet(
        f"color: {color}; background: transparent;" + (" font-weight: 700;" if bold else "")
    )
    return label


def _box(text, color):
    frame = QFrame()
    frame.setObjectName("resumeBox")
    frame.setStyleSheet(
        f"QFrame#resumeBox {{ border: 1px solid {color}; border-radius: 6px; "
        f"background-color: {APP_BG}; }}"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(10, 8, 10, 8)
    layout.addWidget(_label(text, color, wrap=True))
    return frame


def _tool_text(tool):
    return "None" if tool is None or tool <= 0 else f"T{tool}"


def _spindle_text(direction, speed):
    if direction in (1, -1):
        rpm = "?" if speed is None else f"{speed:g}"
        return f"{_SPINDLE_NAMES[direction]} @ {rpm} rpm"
    return "Off" if direction == 0 else "Not set"


def _coolant_text(mist, flood):
    on = [name for name, value in (("Mist", mist), ("Flood", flood)) if value]
    if on:
        return " + ".join(on)
    return "Off" if mist is False or flood is False else "Not set"


class ResumeDialog(FramelessDialog):
    """`state`: resume.ProgramState at the start line; `machine`:
    resume.MachineState; `start`: resume.start_point(...) or None; `note`:
    the arc adjustment sentence, if any. After exec() == Accepted, `lines`
    is the sequence to send."""

    def __init__(self, parent, state, machine, start, note=None):
        super().__init__(parent, "Start From Line")
        self._state = state
        self._machine = machine
        self._start = start
        self.lines = []
        layout = self.panel_layout
        layout.setSpacing(10)

        layout.addWidget(title_label(f"Start From Line {state.line}"))
        caution = _box(_CAUTION, START_LINE_ORANGE)
        caution.setFixedWidth(_WIDTH)
        layout.addWidget(caution)
        if note:
            layout.addWidget(_box(note, ACCENT))

        layout.addLayout(self._build_settings_row())
        layout.addWidget(_label(f"Machine state at line {state.line}", bold=True))
        layout.addLayout(self._build_state_grid())

        self._problems = resume.check(state, machine, start)
        for text in self._problems:
            layout.addWidget(_label("✕ " + text, STATUS_HIGH, wrap=True))
        for text in state.warnings:
            layout.addWidget(_label("! " + text, START_LINE_ORANGE, wrap=True))

        self._sequence_title = _label("", bold=True)
        layout.addWidget(self._sequence_title)
        self._sequence = GcodeEditor(read_only=True)
        self._sequence.setFixedHeight(_SEQUENCE_HEIGHT)
        layout.addWidget(self._sequence)
        layout.addWidget(_label(
            f"These commands are sent first, then the program runs from line {state.line}.",
            DISABLED_TEXT,
        ))

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = dialog_button("Cancel", "reject")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self._start_btn = dialog_button(f"Start from Line {state.line}", "accept")
        self._start_btn.clicked.connect(self._on_start)
        buttons.addWidget(self._start_btn)
        layout.addLayout(buttons)
        cancel.setDefault(True)
        cancel.setFocus()

        self._refresh_sequence()

    # -- building -----------------------------------------------------------

    def _build_settings_row(self):
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(_label("Start line", bold=True))
        row.addWidget(_label(f"{self._state.line} of {self._state.total_lines}"))
        row.addStretch(1)
        self._delay = self._spin(0.0, resume.SPINDLE_DELAY_MAX, 1.0, 1, " s",
                                 resume.SPINDLE_DELAY_DEFAULT)
        row.addWidget(_label("Spindle delay", bold=True))
        row.addLayout(self._stepper(self._delay))
        self._feed = self._spin(resume.APPROACH_FEED_MIN, resume.APPROACH_FEED_MAX, 50.0, 0,
                                " mm/min", resume.default_approach_feed(self._state))
        self._feed.setToolTip("Feed for the move down to the start point")
        row.addWidget(_label("Approach feed", bold=True))
        row.addLayout(self._stepper(self._feed))
        return row

    def _spin(self, low, high, step, decimals, suffix, value):
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        spin.setSuffix(suffix)
        spin.setValue(value)
        spin.setButtonSymbols(QDoubleSpinBox.NoButtons)
        spin.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        spin.setMinimumHeight(_STEP_SIZE)
        spin.setStyleSheet(_SPIN_STYLE)
        spin.valueChanged.connect(self._refresh_sequence)
        return spin

    def _stepper(self, spin):
        # − / + buttons: the on-screen keyboard can't type into a modal
        # dialog, and spin arrows are too small for a finger.
        row = QHBoxLayout()
        row.setSpacing(4)
        for text, steps in (("−", -1), ("+", 1)):
            btn = QPushButton(text)
            btn.setFixedSize(_STEP_SIZE, _STEP_SIZE)
            btn.setStyleSheet(BUTTON_STYLE)
            btn.clicked.connect(partial(spin.stepBy, steps))
            row.addWidget(btn)
            if steps < 0:
                row.addWidget(spin)
        return row

    def _build_state_grid(self):
        state, machine, start = self._state, self._machine, self._start
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        grid.addWidget(_label("Program at this line", DISABLED_TEXT, bold=True), 0, 1)
        grid.addWidget(_label("Machine now", DISABLED_TEXT, bold=True), 0, 2)

        change = resume.needs_tool_change(state, machine)
        tool_program = _tool_text(state.tool) if state.tool is not None else (
            f"{_tool_text(machine.tool)} (no tool change before)")
        if start is not None:
            x, y, z, workspace = start
            position = f"X{x:.3f} Y{y:.3f} Z{z:.3f} mm ({workspace})"
        else:
            position = "No move"
        px, py, pz = machine.position
        unit = "in" if machine.units == "inch" else "mm"
        feed = state.feed_mm
        rows = (
            ("Tool", tool_program,
             f"{_tool_text(machine.tool)} loaded" + (f" → M6 T{change}" if change else ""),
             change is not None),
            ("Spindle", _spindle_text(state.spindle, state.speed),
             _spindle_text(machine.spindle, machine.speed),
             state.spindle is not None and state.spindle != machine.spindle),
            ("Feed rate", "Not set" if feed is None else f"F{feed:g} mm/min", "", False),
            ("Coolant", _coolant_text(state.mist, state.flood),
             _coolant_text(machine.mist, machine.flood),
             (state.mist is not None and bool(state.mist) != machine.mist)
             or (state.flood is not None and bool(state.flood) != machine.flood)),
            ("Units", {"mm": "mm (G21)", "inch": "inch (G20)"}.get(state.units, "Not set"),
             {"mm": "mm (G21)", "inch": "inch (G20)"}[machine.units], False),
            ("Workspace", state.workspace or "Not set", machine.workspace,
             start is not None and start[3] != machine.workspace),
            ("Tool length", (state.tool_length or "Not set")
             + (f" H{state.tool_length_h}" if state.tool_length_h is not None else ""),
             "G43 (on)" if machine.tool_length_on else "G49 (off)",
             state.tool_length in ("G43", "G49")
             and (state.tool_length == "G43") != machine.tool_length_on),
            ("Start position", position,
             f"X{px:.3f} Y{py:.3f} Z{pz:.3f} {unit} ({machine.workspace})", True),
        )
        for row, (name, program, now, changes) in enumerate(rows, start=1):
            grid.addWidget(_label(name, bold=True), row, 0)
            grid.addWidget(_label(program), row, 1)
            # Orange: the resume sequence changes it.
            grid.addWidget(_label(now, START_LINE_ORANGE if changes else TEXT_COLOR), row, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        return grid

    # -- sequence -----------------------------------------------------------

    def _refresh_sequence(self, *_args):
        try:
            lines = (
                resume.sequence(self._state, self._machine, self._start,
                                self._delay.value(), self._feed.value())
                if not self._problems else []
            )
        except resume.ResumeError as exc:
            lines = []
            self._problems = [str(exc)]
        self.lines = lines
        count = len(resume.mdi_lines(lines))
        self._sequence_title.setText(f"Resume sequence ({count} commands)")
        self._sequence.setPlainText("\n".join(lines) if lines else "(Nothing is sent)")
        self._start_btn.setEnabled(bool(lines) and not self._problems)

    def _on_start(self):
        if self._problems or not self.lines:
            return
        self.accept()

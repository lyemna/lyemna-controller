# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Probe page: touch-probe routines for setting work offsets - edges, top
surface, outside/inside corners, pocket/slot/boss/web centers - and tip
calibration on a ring gauge. Modeled on Probe Basic's probing tab.

Each button runs one subroutines/lyemna_probe_*.ngc routine over MDI (see
cnc_ui/probing.py); the routine reports its result in a DEBUG message the
bridge turns into probeResult. The probe's tip, feeds and distances are
set in the Settings dialog (Probe); this page keeps the per-job ones -
Zero X/Y / Zero Z, feature sizes, ring gauge - which save as soon as they
are edited. Both go through the shared ProbeSettingsStore.
"""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..qt_util import connect_while
from .. import probing
from ..theme import (
    ACCENT,
    ACCENT_HOVER,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    PLAY_GREEN,
    START_LINE_ORANGE,
    STATUS_DOT_IDLE,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    TAB_STYLE,
    TEXT_COLOR,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
    ACCENT_TEXT,
    PROBE_PART_EDGE,
    PROBE_PART_FILL,
    TEXT_STRONG,
)
from ..tool_actions import load_probe, probe_tool_number
from .icons import icon
from .message_dialog import ask_confirm, show_error, show_warning
from .position_dro import PositionDRO

# Five buttons side by side (outside corners + inside corners) must fit
# the narrowest pages column (550 px): at 118 x 88 they overlapped there.
_ICON_SIZE = 40
_OP_BUTTON_SIZE = QSize(96, 80)
# After the interpreter goes idle, how long to still wait for the result
# message (it's polled from the error channel one message per tick).
_RESULT_GRACE_MS = 600
# An MDI command LinuxCNC refuses never makes the interpreter busy.
_START_TIMEOUT_MS = 3000

_PART_FILL = QColor(PROBE_PART_FILL)
_PART_EDGE = QColor(PROBE_PART_EDGE)
_PROBE_FILL = QColor(ACCENT_HOVER)
_ARROW = QColor(START_LINE_ORANGE)

_OP_BUTTON_STYLE = BUTTON_STYLE.replace("QPushButton", "QToolButton") + (
    f" QToolButton {{ font-size: 12px; }}"
    f" QToolButton:disabled {{ color: {DISABLED_TEXT}; }}"
)
_FIELD_STYLE = (
    f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 8px; font-size: 14px; }}"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)
_GROUP_TITLE_STYLE = f"color: {TEXT_COLOR}; font-weight: 700; background: transparent;"
_HINT_STYLE = f"color: {DISABLED_TEXT}; font-size: 11px; background: transparent;"
# Corner titles ("Front left") need their group to be clear in a dialog.
_TITLE_SUFFIX = {
    probing.CORNERS_OUT: " outside corner",
    probing.CORNERS_IN: " inside corner",
}


# -- pictograms ----------------------------------------------------------------

def _arrow(painter, start, end):
    painter.setPen(QPen(_ARROW, 4, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(start, end)
    direction = end - start
    length = max((direction.x() ** 2 + direction.y() ** 2) ** 0.5, 1e-6)
    ux, uy = direction.x() / length, direction.y() / length
    head = 9
    left = QPointF(end.x() - ux * head - uy * head * 0.6, end.y() - uy * head + ux * head * 0.6)
    right = QPointF(end.x() - ux * head + uy * head * 0.6, end.y() - uy * head - ux * head * 0.6)
    painter.setPen(Qt.NoPen)
    painter.setBrush(_ARROW)
    painter.drawPolygon(QPolygonF([end, left, right]))


def _probe(painter, center, radius=7):
    painter.setPen(QPen(QColor(TEXT_STRONG), 2))
    painter.setBrush(_PROBE_FILL)
    painter.drawEllipse(center, radius, radius)


def _part(painter, *rects):
    # United, so touching walls (a pocket's frame) outline as one shape.
    path = QPainterPath()
    for x1, y1, x2, y2 in rects:
        rect = QPainterPath()
        rect.addRect(QRectF(x1, y1, x2 - x1, y2 - y1))
        path = path.united(rect)
    painter.setPen(QPen(_PART_EDGE, 2))
    painter.setBrush(_PART_FILL)
    painter.drawPath(path)


def pictogram(picture, size=_ICON_SIZE):
    """Top-view sketch of a probing operation on a 100x100 canvas (+Y up):
    the part in gray, the probe in blue, its moves in orange."""
    shape, xdir, ydir = picture
    ratio = 2.0
    pixmap = QPixmap(int(size * ratio), int(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size / 100.0, size / 100.0)
    P = QPointF

    if shape in ("edge", "corner_out", "corner_in"):
        # Drawn for +X / +Y (screen up), mirrored or turned for the others.
        painter.translate(50, 50)
        if shape == "edge" and xdir == 0:
            painter.rotate(-90 if ydir > 0 else 90)
        else:
            painter.scale(-1 if xdir < 0 else 1, -1 if ydir < 0 else 1)
        painter.translate(-50, -50)

    if shape == "edge":
        _part(painter, (58, 12, 92, 88))
        _probe(painter, P(26, 50))
        _arrow(painter, P(37, 50), P(54, 50))
    elif shape == "surface":
        _part(painter, (12, 64, 88, 90))
        painter.setPen(QPen(_PART_EDGE, 3))
        painter.drawLine(P(50, 8), P(50, 34))
        _probe(painter, P(50, 40))
        _arrow(painter, P(74, 18), P(74, 58))
    elif shape == "corner_out":
        _part(painter, (42, 8, 92, 58))
        _probe(painter, P(16, 33))
        _arrow(painter, P(26, 33), P(39, 33))
        _probe(painter, P(67, 84))
        _arrow(painter, P(67, 74), P(67, 61))
    elif shape == "corner_in":
        _part(painter, (80, 8, 92, 92), (8, 8, 92, 20))
        _probe(painter, P(44, 56))
        _arrow(painter, P(54, 56), P(76, 56))
        _arrow(painter, P(44, 46), P(44, 24))
    elif shape == "pocket":
        walls = []
        if xdir:
            walls += [(8, 8, 22, 92), (78, 8, 92, 92)]
        if ydir:
            walls += [(8, 8, 92, 22), (8, 78, 92, 92)]
        _part(painter, *walls)
        _probe(painter, P(50, 50))
        if xdir:
            _arrow(painter, P(41, 50), P(26, 50))
            _arrow(painter, P(59, 50), P(74, 50))
        if ydir:
            _arrow(painter, P(50, 41), P(50, 26))
            _arrow(painter, P(50, 59), P(50, 74))
    elif shape == "boss":
        if xdir and ydir:
            _part(painter, (32, 32, 68, 68))
        elif xdir:
            _part(painter, (38, 6, 62, 94))
        else:
            _part(painter, (6, 38, 94, 62))
        if xdir:
            _probe(painter, P(12, 50), 6)
            _arrow(painter, P(19, 50), P(31 if ydir else 36, 50))
            _probe(painter, P(88, 50), 6)
            _arrow(painter, P(81, 50), P(69 if ydir else 64, 50))
        if ydir:
            _probe(painter, P(50, 12), 6)
            _arrow(painter, P(50, 19), P(50, 31 if xdir else 36))
            _probe(painter, P(50, 88), 6)
            _arrow(painter, P(50, 81), P(50, 69 if xdir else 64))
    painter.end()
    return pixmap


# -- page ----------------------------------------------------------------------

class ProbePage(QWidget):
    # Settings button: open the Settings dialog's Probe category.
    settingsRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bridge = None
        self._store = None
        self._fields = {}
        self._op_buttons = {}
        self._machine_on = False
        self._homed = False
        self._idle = True
        self._probe_tripped = False
        self._tool_number = -1
        # The operation started and not finished yet, with its state.
        self._pending = None
        self._pending_result = None
        self._pending_busy = False
        self._last_error = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(3, 3, 3, 3)
        root.setSpacing(6)

        self.dro = PositionDRO()
        root.addWidget(self.dro)
        root.addLayout(self._build_header())

        tabs = QTabWidget()
        tabs.setStyleSheet(TAB_STYLE)
        tabs.addTab(self._build_edges_tab(), "Edges && Corners")
        tabs.addTab(self._build_centers_tab(), "Centers")
        tabs.addTab(self._build_calibrate_tab(), "Calibrate")
        root.addWidget(tabs, stretch=1)

        root.addWidget(self._build_results())
        self._show_settings()
        self._update_state()

    # -- building ------------------------------------------------------------

    def _build_header(self):
        # Two rows: the probe's state, then its buttons. In one row they
        # didn't fit a narrow page and the labels were cut.
        header = QVBoxLayout()
        header.setSpacing(6)
        status = QHBoxLayout()
        status.setSpacing(6)
        self._tool_label = QLabel()
        self._input_label = QLabel()
        for label in (self._tool_label, self._input_label):
            label.setMinimumHeight(30)
            status.addWidget(label)
        status.addStretch(1)
        header.addLayout(status)
        row = QHBoxLayout()
        row.setSpacing(6)
        header.addLayout(row)

        self._load_btn = QPushButton("Load Probe")
        self._load_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        self._load_btn.setMinimumHeight(36)
        self._load_btn.clicked.connect(self._load_probe)
        row.addWidget(self._load_btn)

        # Measure-only when off: the routines then leave the work offsets.
        self._set_xy_btn = self._toggle("Zero X/Y", "Make the measured X/Y zero in the active work offset")
        self._set_xy_btn.toggled.connect(lambda on: self._commit(set_xy=on))
        row.addWidget(self._set_xy_btn)
        self._set_z_btn = self._toggle("Zero Z", "Make the measured top Z zero in the active work offset")
        self._set_z_btn.toggled.connect(lambda on: self._commit(set_z=on))
        row.addWidget(self._set_z_btn)

        settings_btn = QPushButton("Settings")
        settings_btn.setIcon(icon("settings.svg"))
        settings_btn.setToolTip("Probe tip, feeds, distances and clearances")
        settings_btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        settings_btn.setMinimumHeight(36)
        settings_btn.clicked.connect(self.settingsRequested.emit)
        row.addStretch(1)
        row.addWidget(settings_btn)
        return header

    def _toggle(self, text, tooltip):
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setToolTip(tooltip)
        btn.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
        btn.setMinimumHeight(36)
        return btn

    def _op_button(self, key):
        op = probing.OPERATIONS_BY_KEY[key]
        btn = QToolButton()
        btn.setText(op.title)
        btn.setIcon(pictogram(op.picture))
        btn.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        btn.setFixedSize(_OP_BUTTON_SIZE)
        btn.setStyleSheet(_OP_BUTTON_STYLE)
        btn.setToolTip(f"{op.title} ({op.group})\nStart: {op.start}")
        btn.clicked.connect(lambda _checked=False, k=key: self._start(k))
        self._op_buttons[key] = btn
        return btn

    def _group(self, title, layout):
        box = QVBoxLayout()
        box.setSpacing(6)
        label = QLabel(title)
        label.setStyleSheet(_GROUP_TITLE_STYLE)
        box.addWidget(label)
        box.addLayout(layout)
        box.addStretch(1)
        return box

    def _grid(self, rows):
        grid = QGridLayout()
        grid.setSpacing(6)
        for r, keys in enumerate(rows):
            for c, key in enumerate(keys):
                if key:
                    grid.addWidget(self._op_button(key), r, c)
        return grid

    def _build_edges_tab(self):
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(6, 8, 6, 6)
        layout.setSpacing(16)
        # Laid out as seen from above: back at the top, front at the bottom.
        layout.addLayout(self._group("Outside corners, edges and top", self._grid((
            ("out_back_left", "edge_back", "out_back_right"),
            ("edge_left", "surface_z", "edge_right"),
            ("out_front_left", "edge_front", "out_front_right"),
        ))))
        layout.addLayout(self._group("Inside corners", self._grid((
            ("in_back_left", "in_back_right"),
            ("in_front_left", "in_front_right"),
        ))))
        layout.addStretch(1)
        return tab

    def _build_centers_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(6, 8, 6, 6)
        layout.setSpacing(10)
        sizes = QHBoxLayout()
        sizes.setSpacing(16)
        for key in ("x_size", "y_size"):
            sizes.addLayout(self._field_row(key))
        sizes.addStretch(1)
        layout.addLayout(sizes)
        # One group above the other: six buttons in a row don't fit a
        # narrow page.
        for title, keys in (
            ("Inside (pocket, bore, slot)", ("pocket", "slot_x", "slot_y")),
            ("Outside (boss, web)", ("boss", "web_x", "web_y")),
        ):
            row = QHBoxLayout()
            row.addLayout(self._group(title, self._grid((keys,))))
            row.addStretch(1)
            layout.addLayout(row)
        layout.addStretch(1)
        return tab

    def _build_calibrate_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(6, 8, 6, 6)
        layout.setSpacing(10)
        text = QLabel(
            "Measures the probe calibration offset in a ring gauge of known size: "
            "how much smaller the probe acts than its tip diameter, from the stylus "
            "deflection before it triggers. Clamp the ring, lower the probe into it "
            "near the center, then Calibrate. Calibrate again after changing the "
            "stylus or the feeds."
        )
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        layout.addWidget(text)
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addLayout(self._field_row("ring_diameter"))
        row.addLayout(self._field_row("cal_offset"))
        row.addStretch(1)
        layout.addLayout(row)
        # Under the fields, not beside them: there is no room on a narrow page.
        self._tip_label = QLabel()
        self._tip_label.setWordWrap(True)
        self._tip_label.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        layout.addWidget(self._tip_label)
        button_row = QHBoxLayout()
        button_row.addWidget(self._op_button("calibrate"))
        button_row.addStretch(1)
        layout.addLayout(button_row)
        layout.addStretch(1)
        return tab

    def _field_row(self, key):
        spec = probing.field_spec(key)
        column = QVBoxLayout()
        column.setSpacing(2)
        label = QLabel(f"{spec.label} ({spec.unit})")
        label.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        label.setToolTip(spec.help)
        column.addWidget(label)
        edit = QLineEdit()
        edit.setStyleSheet(_FIELD_STYLE)
        edit.setMinimumHeight(36)
        edit.setFixedWidth(170)
        edit.setMaxLength(16)
        edit.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        edit.setToolTip(spec.help)
        edit.editingFinished.connect(lambda k=key, e=edit: self._on_field_edited(k, e))
        column.addWidget(edit)
        hint = QLabel(spec.help)
        hint.setStyleSheet(_HINT_STYLE)
        hint.setWordWrap(True)
        # Wraps narrower on a narrow page (two fields side by side), never
        # narrower than the field above it.
        hint.setMinimumWidth(170)
        hint.setMaximumWidth(330)
        column.addWidget(hint)
        self._fields[key] = edit
        return column

    def _build_results(self):
        frame = QFrame()
        frame.setObjectName("probeResults")
        frame.setStyleSheet(
            f"QFrame#probeResults {{ border: 1px solid {BORDER}; border-radius: 4px; }}"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        top = QHBoxLayout()
        title = QLabel("Result")
        title.setStyleSheet(_GROUP_TITLE_STYLE)
        top.addWidget(title)
        self._status = QLabel("")
        self._status.setWordWrap(True)
        top.addWidget(self._status, stretch=1)
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setStyleSheet(STOP_BUTTON_STYLE + WIDE_BUTTON_PADDING)
        self._stop_btn.setMinimumSize(110, 40)
        self._stop_btn.clicked.connect(self._stop)
        top.addWidget(self._stop_btn)
        layout.addLayout(top)

        values = QGridLayout()
        values.setHorizontalSpacing(12)
        self._result_labels = {}
        for i, (key, text) in enumerate(probing.RESULT_LABELS.items()):
            name = QLabel(text)
            name.setStyleSheet(f"color: {DISABLED_TEXT}; background: transparent;")
            value = QLabel("—")
            value.setStyleSheet(
                f"color: {TEXT_COLOR}; font-family: monospace; font-size: 16px; "
                "font-weight: 700; background: transparent;"
            )
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            values.addWidget(name, 0, i)
            values.addWidget(value, 1, i)
            self._result_labels[key] = value
        layout.addLayout(values)
        self._set_status("Ready", TEXT_COLOR)
        return frame

    # -- bridge --------------------------------------------------------------

    def bind(self, bridge, store):
        """`store`: the shared ProbeSettingsStore, also edited from the
        Settings dialog."""
        self.bridge = bridge
        self._store = store
        self.dro.bind(bridge)
        connect_while(store.changed, self, lambda _settings: self._show_settings())
        self._show_settings()

        bridge.machineOnChanged.connect(self._on_machine_on)
        bridge.homedChanged.connect(self._on_homed)
        bridge.interpIdleChanged.connect(self._on_idle)
        bridge.probeChanged.connect(self._on_probe_input)
        connect_while(bridge.toolChanged, self, lambda number, _d, _z: self._on_tool(number))
        bridge.probeResult.connect(self._on_result)
        bridge.errorReceived.connect(self._on_error)
        self._update_state()

    def _on_machine_on(self, on):
        if on != self._machine_on:
            self._machine_on = on
            self._update_state()

    def _on_homed(self, x, y, z):
        homed = bool(x and y and z)
        if homed != self._homed:
            self._homed = homed
            self._update_state()

    def _on_probe_input(self, tripped):
        if tripped != self._probe_tripped:
            self._probe_tripped = tripped
            self._update_state()

    def _on_tool(self, number):
        if number != self._tool_number:
            self._tool_number = number
            self._update_state()

    def _probe_tool(self):
        return probe_tool_number(self.bridge) if self.bridge is not None else None

    def _update_state(self):
        probe_tool = self._probe_tool()
        loaded = probe_tool is not None and self._tool_number == probe_tool
        self._tool_label.setText(
            f"Probe T{probe_tool}: in spindle" if loaded
            else f"Probe T{probe_tool or '?'}: not loaded"
        )
        self._tool_label.setStyleSheet(_chip_style(PLAY_GREEN if loaded else STATUS_DOT_IDLE))
        self._input_label.setText("Input: TRIGGERED" if self._probe_tripped else "Input: clear")
        self._input_label.setStyleSheet(
            _chip_style(STATUS_HIGH if self._probe_tripped else PLAY_GREEN)
        )
        running = self._pending is not None
        for btn in self._op_buttons.values():
            btn.setEnabled(not running)
        self._load_btn.setEnabled(not running and not loaded and self.bridge is not None)
        self._stop_btn.setEnabled(running)
        for edit in self._fields.values():
            edit.setEnabled(not running)
        self._set_xy_btn.setEnabled(not running)
        self._set_z_btn.setEnabled(not running)

    # -- settings ------------------------------------------------------------

    @property
    def _settings(self):
        return self._store.settings if self._store is not None else probing.ProbeSettings()

    def _show_settings(self):
        settings = self._settings
        for key, edit in self._fields.items():
            spec = probing.field_spec(key)
            edit.setText(f"{getattr(settings, key):.{spec.decimals}f}")
        for btn, on in ((self._set_xy_btn, settings.set_xy), (self._set_z_btn, settings.set_z)):
            btn.blockSignals(True)
            btn.setChecked(on)
            btn.blockSignals(False)
        self._tip_label.setText(
            f"Tip diameter: {settings.tip_diameter:.4f} mm (Settings > Probe)\n"
            f"Effective diameter: {settings.effective_tip:.4f} mm"
        )

    def _on_field_edited(self, key, edit):
        spec = probing.field_spec(key)
        try:
            value = probing.parse_number(spec, edit.text())
        except ValueError as exc:
            self._settings_problem(str(exc))
            return
        if round(value, spec.decimals) == round(getattr(self._settings, key), spec.decimals):
            self._show_settings()  # normalizes the text
            return
        self._commit(**{key: value})

    def _commit(self, **changes):
        """Apply and save setting changes; a rejected change puts the
        fields back to the saved values."""
        if self._store is None:
            self._show_settings()
            return False
        try:
            self._store.update(**changes)
        except ValueError as exc:
            self._settings_problem(str(exc))
            return False
        return True

    def _settings_problem(self, message):
        self._show_settings()
        self._set_status(message, STATUS_HIGH)

    # -- running -------------------------------------------------------------

    def _load_probe(self):
        if self.bridge is not None and self._can_command("Load Probe"):
            load_probe(self.bridge)

    def _can_command(self, title):
        if self.bridge is None or self.bridge.is_simulated:
            show_warning(self, title, "Probing needs a running LinuxCNC machine.")
            return False
        if not self._machine_on:
            show_warning(self, title, "Turn the machine on first.")
            return False
        if not self._idle:
            show_warning(self, title, "The machine is busy - wait for it to finish or stop it.")
            return False
        return True

    def _start(self, key):
        op = probing.OPERATIONS_BY_KEY[key]
        title = f"Probe: {op.title}" + _TITLE_SUFFIX.get(op.group, "")
        if self._pending is not None or not self._can_command(title):
            return
        if not self._homed:
            show_warning(self, title, "Home all axes before probing.")
            return
        probe_tool = self._probe_tool()
        if self._tool_number != probe_tool:
            if ask_confirm(
                self, title,
                f"The probe (T{probe_tool}) is not in the spindle. Load it now?\n"
                "Start the probing again once it is loaded.",
                confirm="Load Probe", cancel="Cancel",
            ):
                load_probe(self.bridge)
            return
        if self._probe_tripped:
            show_error(
                self, title,
                "The probe input is already triggered. Check the probe and its "
                "cable (and that nothing touches the stylus) before probing.",
            )
            return
        try:
            command = probing.build_call(op, self._settings, probe_tool)
        except ValueError as exc:
            show_error(self, title, f"Check the probe settings: {exc}")
            return

        if op.calibration:
            effect = "Measures only - work offsets are not changed."
        else:
            zeroes = [axis for axis, on in (
                ("X", "x" in op.results and self._settings.set_xy),
                ("Y", "y" in op.results and self._settings.set_xy),
                ("Z", "z" in op.results and self._settings.set_z),
            ) if on]
            effect = (
                f"Sets {'/'.join(zeroes)} to zero in the active work offset." if zeroes
                else "Measures only - work offsets are not changed."
            )
        if not ask_confirm(
            self, title,
            f"Probe position before Start:\n{op.start}\n\n{effect}\n"
            "The spindle is stopped first. Keep a hand near the E-Stop.",
            confirm="Start", cancel="Cancel",
        ):
            return

        self._pending = op
        self._pending_result = None
        self._pending_busy = False
        self._last_error = ""
        self._clear_results()
        self._set_status(f"Probing {op.title.lower()}…", ACCENT_HOVER)
        self._update_state()
        self.bridge.mdi(command)
        QTimer.singleShot(_START_TIMEOUT_MS, self._check_started)

    def _stop(self):
        if self.bridge is not None:
            self.bridge.abort_program()
        if self._pending is not None:
            self._finish(f"Stopped - {self._pending.title} not finished.", START_LINE_ORANGE)

    def _check_started(self):
        if self._pending is not None and not self._pending_busy and self._pending_result is None:
            self._finish(
                f"Failed: {self._last_error or 'LinuxCNC did not start the probing routine.'}",
                STATUS_HIGH,
            )

    def _on_idle(self, idle):
        self._idle = idle
        if self._pending is None:
            self._update_state()
            return
        if not idle:
            self._pending_busy = True
        elif self._pending_busy:
            QTimer.singleShot(_RESULT_GRACE_MS, self._complete)

    def _on_error(self, text):
        if self._pending is not None:
            self._last_error = text

    def _on_result(self, result):
        if self._pending is None:
            return
        self._pending_result = result
        self._show_result(self._pending, result)
        if self._idle and not self._pending_busy:
            # Finished between two polls - the busy state was never seen.
            self._complete()

    def _complete(self):
        op = self._pending
        if op is None:
            return
        result = self._pending_result
        if result is None:
            self._finish(
                f"Failed: {self._last_error or 'the probing routine stopped without a result.'}",
                STATUS_HIGH,
            )
            return
        self._finish(f"{op.title}: done.", PLAY_GREEN)
        if op.calibration:
            self._apply_calibration(result)

    def _finish(self, message, color):
        self._pending = None
        self._set_status(message, color)
        self._update_state()

    def _apply_calibration(self, result):
        width_x = result.values.get("width_x")
        width_y = result.values.get("width_y")
        if width_x is None or width_y is None:
            show_error(self, "Calibrate", "The calibration result is incomplete.")
            return
        settings = self._settings
        try:
            offset = probing.calibration_offset(settings, width_x, width_y)
        except ValueError as exc:
            self._set_status(f"Calibration rejected: {exc}", STATUS_HIGH)
            show_error(self, "Calibrate", str(exc))
            return
        if ask_confirm(
            self, "Calibrate",
            f"Measured probe calibration offset: {offset:+.6f} mm\n"
            f"(was {settings.cal_offset:+.6f} mm; effective diameter "
            f"{settings.tip_diameter + offset:.4f} mm, X/Y spans "
            f"{width_x:.4f} / {width_y:.4f} mm)\n\nUse it from now on?",
            confirm="Use", cancel="Discard",
        ) and self._commit(cal_offset=offset):
            self._set_status(f"Probe calibration offset set to {offset:+.6f} mm.", PLAY_GREEN)

    # -- results -------------------------------------------------------------

    def _clear_results(self):
        for label in self._result_labels.values():
            label.setText("—")

    def _show_result(self, op, result):
        for key, label in self._result_labels.items():
            value = result.values.get(key)
            label.setText(f"{value:.4f}" if key in op.results and value is not None else "—")

    def _set_status(self, message, color):
        self._status.setText(message)
        self._status.setStyleSheet(f"color: {color}; font-weight: 600; background: transparent;")


def _chip_style(color):
    return (
        f"color: {ACCENT_TEXT}; background-color: {color}; border-radius: 4px; "
        "padding: 4px 10px; font-weight: 600;"
    )

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ncCam page: from a STEP part to a program on the machine, in four steps
(Model, Stock & Zero, Operations, Preview & Load). Its 3D view
(nccam_view.py) takes the left column while the page is open.

Reading the file, analysing the part and planning run in a worker thread
(the Raspberry Pi needs a few seconds on a large part); each request has
a ticket, so a result that arrives after a newer request is dropped. The
CAM itself is in cnc_ui/nccam (no Qt). See docs/dev/nccam.md.

"Simulate a G-code program" (the Model step's last card) uses the same
steps for any program, the loaded one or a file from nc_files: Stock &
Zero places the stock under it, then Preview plays it and checks it
(nccam/gcode_sim.py). The Operations step is skipped then.
"""

import os
import threading
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import file_manager, viewport_config
from ..qt_util import connect_while
from ..nccam import design_geometry, gcode, gcode_sim, heightmap, materials, model, planner, simulate
from ..nccam.kernel_mesh import read_part
from ..nccam.step_reader import StepError
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_STYLE,
    COMBO_STYLE,
    DISABLED_TEXT,
    NCCAM_FEATURE_COLORS,
    NCCAM_MATERIAL_COLORS,
    NCCAM_STOCK_COLOR,
    PANEL_BG,
    PLAY_BUTTON_STYLE,
    STATUS_HIGH,
    STATUS_DOT_ACTIVE,
    STATUS_MID,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
)
from . import gcode_interp
from .file_browser_dialog import FileBrowserDialog
from .message_dialog import ask_confirm, show_error, show_info

STEP_EXTENSIONS = (".step", ".stp")
STEPS = ("Model", "Stock & Zero", "Operations", "Preview & Load")
_SIDE_MARGIN = 2.0      # Fit to part: on each side
_TOP_MARGIN = 1.0       # Fit to part: on top
_SPEEDS = {"Slow": 5.0, "Normal": 20.0, "Fast": 80.0}   # x real time
_TICK_MS = 33

_SECTION = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;"
_CARD = (
    "QFrame#card {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 6px;"
    "}"
)
_CHOICE_STYLE = (
    "QToolButton {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; border: 2px solid {BORDER}; "
    "border-radius: 6px; padding: 6px; font-size: 13px; font-weight: 600;"
    "}"
    f"QToolButton:hover {{ background-color: {BUTTON_HOVER}; }}"
    f"QToolButton:checked {{ border: 2px solid {ACCENT}; color: {TEXT_STRONG}; }}"
    f"QToolButton:disabled {{ color: {DISABLED_TEXT}; }}"
)
_FIELD_STYLE = (
    "QDoubleSpinBox, QLineEdit {"
    f"background-color: {BUTTON_BG}; color: {TEXT_STRONG}; border: 1px solid {BORDER}; "
    "border-radius: 4px; padding: 4px 8px; font-size: 14px;"
    "}"
    f"QDoubleSpinBox:disabled, QLineEdit:disabled {{ color: {DISABLED_TEXT}; }}"
)
_ZERO_NAMES = (("front left", "front", "front right"), ("left", "centre", "right"),
               ("back left", "back", "back right"))


def _label(text, style=None, wrap=False):
    label = QLabel(text)
    label.setStyleSheet(style or f"color: {TEXT_COLOR};")
    label.setWordWrap(wrap)
    return label


def _card():
    frame = QFrame()
    frame.setObjectName("card")
    frame.setStyleSheet(_CARD)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 10, 12, 12)
    layout.setSpacing(8)
    return frame, layout


def _button(text, slot=None, style=BUTTON_STYLE + WIDE_BUTTON_PADDING, height=40):
    button = QPushButton(text)
    button.setStyleSheet(style)
    button.setMinimumHeight(height)
    if slot is not None:
        button.clicked.connect(slot)
    return button


def _dot(color, size=12):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(QRectF(0, 0, size, size), size / 4, size / 4)
    painter.end()
    return pixmap


def _spin(value, low, high, decimals=2, suffix=" mm"):
    box = QDoubleSpinBox()
    box.setRange(low, high)
    box.setDecimals(decimals)
    box.setValue(value)
    box.setSuffix(suffix)
    box.setButtonSymbols(QDoubleSpinBox.NoButtons)
    box.setStyleSheet(_FIELD_STYLE)
    box.setMinimumHeight(36)
    return box


def _duration(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


class _Worker(QObject):
    """Runs a function in a thread; `done` comes back on the UI thread."""

    done = Signal(str, int, object, object)     # job, ticket, result, error

    def run(self, job, ticket, fn):
        def target():
            try:
                outcome = (fn(), None)
            except Exception as exc:  # noqa: BLE001 - shown to the operator
                outcome = (None, exc)
            try:
                self.done.emit(job, ticket, *outcome)
            except RuntimeError:
                pass  # the page was deleted meanwhile (theme rebuild): drop it

        threading.Thread(target=target, name=f"nccam-{job}", daemon=True).start()


class _OpBar(QWidget):
    """The playback bar: one coloured span per operation, the part played
    so far darker; a tap seeks there."""

    seek = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(18)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._spans = []        # (start s, end s, colour)
        self._total = 1.0
        self._now = 0.0

    def set_spans(self, spans, total):
        self._spans, self._total, self._now = spans, max(total, 1e-6), 0.0
        self.update()

    def set_now(self, now):
        self._now = now
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(BUTTON_BG))
        painter.drawRoundedRect(QRectF(0, h / 2 - 4, w, 8), 4, 4)
        for start, end, color in self._spans:
            x0, x1 = w * start / self._total, w * end / self._total
            c = QColor(color)
            if end <= self._now:
                c = c.darker(170)
            painter.setBrush(c)
            painter.drawRect(QRectF(x0, h / 2 - 4, max(1.0, x1 - x0 - 1), 8))
        x = w * self._now / self._total
        painter.setBrush(QColor(TEXT_STRONG))
        painter.drawRoundedRect(QRectF(x - 2, 1, 4, h - 2), 2, 2)
        painter.end()

    def mousePressEvent(self, event):
        self.seek.emit(self._total * max(0.0, min(1.0, event.position().x() / max(1, self.width()))))


class NcCamPage(QWidget):
    loadRequested = Signal(str)     # a saved program to load on the machine
    # "Design a Part…": open the Design section (the part designer).
    designRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._view = None
        self._tool_table = None
        self._tool_library = None
        self._limits = materials.MachineLimits()
        self._worker = _Worker(self)
        self._worker.done.connect(self._on_done)
        self._tickets = {}
        self._mesh = None
        self._up = (0.0, 0.0, 1.0)
        self._turns = 0
        self._part = None
        self._features = None
        self._setup = planner.Setup()
        self._operations = []
        self._ops_for = None            # (part id, stock) the rows were made for
        self._program = None
        self._gcode = ""
        self._checks = None
        self._saved_path = None
        self._play = None               # playback state
        # "step": a part (STEP file or design) to make a program for;
        # "gcode": a G-code program to simulate (self._gsim).
        self._source = "step"
        self._gsim = None               # {"path", "moves", "tools", "notes"}
        self._loaded_program = None     # callable: the machine's loaded file, or None
        self._spindle_tool = None       # the tool in the spindle (bridge)
        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._tick)

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(8)

        header = QHBoxLayout()
        title = QVBoxLayout()
        title.setSpacing(0)
        title.addWidget(_label("ncCam", f"color: {TEXT_STRONG}; font-size: 18px; font-weight: 700;"))
        title.addWidget(_label("STEP file to G-code", f"color: {TEXT_MUTED}; font-size: 12px;"))
        header.addLayout(title)
        header.addStretch(1)
        self._file_label = _label("", f"color: {TEXT_COLOR}; font-weight: 600;")
        header.addWidget(self._file_label)
        root.addLayout(header)

        self._steps_bar = QWidget()
        steps = QHBoxLayout(self._steps_bar)
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(4)
        self._step_group = QButtonGroup(self)
        self._step_group.setExclusive(True)
        self._step_buttons = []
        for i, name in enumerate(STEPS):
            button = QPushButton(f"{i + 1}  {name}".replace("&", "&&"))  # not a shortcut
            button.setCheckable(True)
            button.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 10px; font-weight: 600; }"
                                 f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}")
            button.setMinimumHeight(38)
            button.clicked.connect(lambda _c=False, i=i: self._go(i))
            self._step_group.addButton(button, i)
            self._step_buttons.append(button)
            steps.addWidget(button, stretch=1)
        root.addWidget(self._steps_bar)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_model_step())
        self._stack.addWidget(self._build_stock_step())
        self._stack.addWidget(self._build_operations_step())
        self._stack.addWidget(self._build_preview_step())
        root.addWidget(self._stack, stretch=1)

        footer = QHBoxLayout()
        self._back_btn = _button("Back", self._back)
        footer.addWidget(self._back_btn)
        self._status = _label("", f"color: {TEXT_MUTED};", wrap=True)
        footer.addWidget(self._status, stretch=1)
        self._next_btn = _button("Next", self._next, PLAY_BUTTON_STYLE + WIDE_BUTTON_PADDING)
        footer.addWidget(self._next_btn)
        root.addLayout(footer)

        self._go(0)

    # -- wiring ----------------------------------------------------------

    def set_view(self, view):
        self._view = view
        view.facePicked.connect(self._on_face_picked)
        view.zeroPicked.connect(self._on_zero_picked)

    def bind(self, bridge, tool_table):
        self._tool_table = tool_table
        tool_table.changed.connect(self._on_tools_changed)
        # A simulated program's moves before its first M6 cut with it.
        connect_while(bridge.toolChanged, self, self._on_spindle_tool)
        bridge.axisLimitsChanged.connect(self._on_axis_limits)
        try:
            velocity = float(bridge.read_ini_value("TRAJ", "MAX_LINEAR_VELOCITY") or 0)
        except ValueError:
            velocity = 0.0
        if velocity > 0:
            self._limits = materials.MachineLimits(max_feed=velocity * 60, rapid=velocity * 60,
                                                   travel=self._limits.travel)

    def _on_spindle_tool(self, number, _diameter, _z_offset):
        self._spindle_tool = number if number and number > 0 else None

    def set_loaded_program_source(self, source):
        """`source()`: the path of the program loaded on the machine, or
        None (the main window passes the Program page's)."""
        self._loaded_program = source

    def _on_axis_limits(self, limits):
        if all(axis in limits for axis in "XYZ"):
            travel = tuple(tuple(limits[a]) for a in "XYZ")
            self._limits = materials.MachineLimits(self._limits.max_feed, self._limits.rapid,
                                                   self._limits.rpm_min, self._limits.rpm_max, travel)

    def set_tool_library(self, store):
        """Bits set in the tool library tell ncCam a tool's type, flutes and
        flute length (the name is read only for tools without one)."""
        self._tool_library = store
        store.changed.connect(self._on_tool_library_changed)
        if self._view is not None:
            self._view.set_tool_library(store)

    def _tools(self):
        if self._tool_table is None:
            return []
        library = self._tool_library.library if self._tool_library is not None else None
        tools = (materials.tool_from_table(t, library) for t in self._tool_table.tools())
        return [t for t in tools if t is not None]

    def _on_tool_library_changed(self, _library):
        self._on_tools_changed()

    def _on_tools_changed(self):
        if self._source == "gcode":
            if self._gsim is not None:
                self._gsim["tools"], self._gsim["notes"] = gcode_sim.resolve_tools(
                    self._gsim["moves"], self._tools())
                self._program = None
                if self._stack.currentIndex() == 1:
                    self._show_gcode_paths()
            return
        if self._stack.currentIndex() == 2:
            self._refresh_operations(keep=True)

    def _run(self, job, fn):
        ticket = self._tickets.get(job, 0) + 1
        self._tickets[job] = ticket
        self._set_busy(True)
        self._worker.run(job, ticket, fn)
        return ticket

    def _set_busy(self, busy, text=""):
        self._next_btn.setEnabled(not busy and self._can_go_next())
        if busy:
            self._status.setText(text or "Working…")
        elif text:
            self._status.setText(text)

    def _on_done(self, job, ticket, result, error):
        if ticket != self._tickets.get(job):
            return  # superseded
        self._set_busy(False, " ")
        if error is not None:
            if isinstance(error, planner.PlanCancelled):
                return
            message = str(error) if isinstance(
                error, (StepError, ValueError, gcode_interp.GcodeParseError, OSError)) else \
                f"{type(error).__name__}: {error}"
            show_error(self, "ncCam", message)
            self._status.setText("")
            return
        getattr(self, f"_on_{job}_done")(result)

    # -- navigation ------------------------------------------------------

    def _can_go_next(self):
        step = self._stack.currentIndex()
        if self._source == "gcode":
            return step < 2 and self._gsim is not None
        if step == 0:
            return self._features is not None
        if step == 1:
            return self._features is not None
        if step == 2:
            return any(o.enabled and o.tool is not None for o in self._operations)
        return False

    def _go(self, step):
        gcode_mode = self._source == "gcode"
        ready = self._gsim is not None if gcode_mode else self._features is not None
        if step > 0 and not ready:
            step = 0
        if gcode_mode and step == 2:
            step = 1  # no operations: the program is already made
        if step == 3 and self._program is None:
            step = 1 if gcode_mode else min(step, 2)
        self._stop_play()
        self._stack.setCurrentIndex(step)
        self._step_buttons[step].setChecked(True)
        for i, b in enumerate(self._step_buttons):
            b.setEnabled(i == 0 or ready and (i < 3 or self._program is not None)
                         and not (gcode_mode and i == 2))
        self._back_btn.setEnabled(step > 0)
        self._next_btn.setVisible(step < 3)
        texts = ("Next: Stock", "Simulate", "", "") if gcode_mode else \
            ("Next: Stock", "Next: Operations", "Make toolpaths", "")
        self._next_btn.setText(texts[step])
        self._next_btn.setEnabled(self._can_go_next())
        if step == 2:
            self._refresh_operations(keep=True)
        if gcode_mode and step == 1:
            self._show_gcode_paths()
        self._update_view()

    def _back(self):
        step = self._stack.currentIndex() - 1
        if self._source == "gcode" and step == 2:
            step = 1
        self._go(max(0, step))

    def _next(self):
        step = self._stack.currentIndex()
        if self._source == "gcode" and step == 1:
            self._simulate_gcode()
        elif step == 2:
            self._make_toolpaths()
        else:
            self._go(step + 1)

    def _update_view(self):
        if self._view is None:
            return
        step = self._stack.currentIndex()
        gcode_mode = self._source == "gcode"
        self._view.set_pick_mode({0: None if gcode_mode else "face", 1: "zero"}.get(step))
        self._view.set_layers(
            part=not gcode_mode,
            stock=step > 0,
            zeros=step == 1,
            outline=step < 2 and not gcode_mode,
            # A program to simulate: its path over the stock while placing it.
            paths=(step == 1 and gcode_mode) or (step == 2 and self._program is not None)
            or (step == 3 and self._show_paths_btn.isChecked()),
            sim=step == 3 and self._show_stock_btn.isChecked(),
            tool=step == 3,
        )

    # -- step 1: model ----------------------------------------------------

    def _build_model_step(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(_label("Your part", f"color: {TEXT_STRONG}; font-size: 16px; font-weight: 700;"))
        layout.addWidget(_label("Open a STEP file, or design a part here. ncCam finds the pockets, "
                                "holes and outline for you.", f"color: {TEXT_MUTED};", wrap=True))
        row = QHBoxLayout()
        row.addWidget(_button("Open STEP File…", self._open_file))
        row.addWidget(_button("Design a Part…", self.designRequested.emit))
        self._part_info = _label("No part yet", f"color: {TEXT_COLOR};")
        row.addWidget(self._part_info, stretch=1)
        layout.addLayout(row)

        card, card_layout = _card()
        self._sides_card = card
        card_layout.addWidget(_label("WHICH SIDE FACES UP?", _SECTION))
        grid = QGridLayout()
        grid.setSpacing(6)
        self._side_group = QButtonGroup(self)
        self._side_group.setExclusive(True)
        self._side_buttons = {}
        for i, name in enumerate(model.SIDES):
            button = QToolButton()
            button.setText(name)
            button.setCheckable(True)
            button.setStyleSheet(_CHOICE_STYLE)
            button.setMinimumSize(120, 44)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            button.clicked.connect(lambda _c=False, n=name: self._set_up(model.SIDES[n]))
            self._side_group.addButton(button)
            self._side_buttons[name] = button
            grid.addWidget(button, i // 3, i % 3)
        card_layout.addLayout(grid)
        turn_row = QHBoxLayout()
        turn_row.addWidget(_label("Or tap a flat face of the part in the 3D view to put it on top.",
                                  f"color: {TEXT_MUTED};", wrap=True), stretch=1)
        self._turn_btn = _button("Turn 90°", self._turn)
        turn_row.addWidget(self._turn_btn)
        card_layout.addLayout(turn_row)
        layout.addWidget(card)

        card, card_layout = _card()
        self._found_card = card
        card_layout.addWidget(_label("FOUND IN THIS PART", _SECTION))
        self._found_layout = QVBoxLayout()
        self._found_layout.setSpacing(4)
        card_layout.addLayout(self._found_layout)
        layout.addWidget(card)
        self._model_notes = _label("", f"color: {STATUS_MID};", wrap=True)
        layout.addWidget(self._model_notes)

        card, card_layout = _card()
        card_layout.addWidget(_label("SIMULATE A G-CODE PROGRAM", _SECTION))
        card_layout.addWidget(_label(
            "Play a program on a block of stock before you run it: pick the stock size and "
            "where its zero is, then watch the material being cut and read the checks.",
            f"color: {TEXT_MUTED};", wrap=True))
        row = QHBoxLayout()
        row.addWidget(_button("Simulate the Loaded Program", self._simulate_loaded))
        row.addWidget(_button("Open G-code…", self._open_gcode))
        row.addStretch(1)
        card_layout.addLayout(row)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    # -- a G-code program to simulate ----------------------------------------

    def _simulate_loaded(self):
        path = self._loaded_program() if self._loaded_program is not None else None
        if not path:
            show_info(self, "Simulate", "No program is loaded. Load one on the Program page, "
                                        "or open a G-code file here.")
            return
        self.simulate_gcode(path)

    def _open_gcode(self):
        path = FileBrowserDialog.get_open_path(self, file_manager.default_nc_root(),
                                               title="Simulate G-code", confirm="Open")
        if path is not None:
            self.simulate_gcode(path)

    def simulate_gcode(self, path):
        """Read the program at `path` (in the worker: the interpreter may
        take a while on a big file), then on to Stock & Zero."""
        path = Path(path)
        initial = self._spindle_tool

        def work():
            text = path.read_bytes().decode("ascii", errors="replace")
            parsed = gcode_interp.parse_gcode_points(str(path))
            return path, gcode_sim.moves_from_parse(parsed, text, initial)

        self._file_label.setText(path.name)
        self._run("gcode", work)
        self._set_busy(True, f"Reading {path.name}…")

    def _on_gcode_done(self, result):
        path, moves = result
        tools, notes = gcode_sim.resolve_tools(moves, self._tools())
        self._gsim = {"path": path, "moves": moves, "tools": tools, "notes": notes}
        self._source = "gcode"
        self._part = self._features = self._mesh = None
        self._program = None
        self._saved_path = None
        self._setup = gcode_sim.fit_setup(moves, tools, self._setup)
        self._part_info.setText(f"G-code: {path.name} · {len(moves):,} moves")
        self._found_card.setVisible(False)
        self._sides_card.setVisible(False)
        self._model_notes.setText("")
        self._apply_source()
        if self._view is not None:
            self._view.clear()
        self._fit_btn.setChecked(True)
        self._set_sizes(self._setup.stock_size)
        self._sync_zero()
        self._go(1)
        if self._view is not None:
            self._view.fit()

    def _apply_source(self):
        """Show what the source needs: material and tabs only for a part."""
        part = self._source == "step"
        self._material_card.setVisible(part)
        self._tabs_card.setVisible(part)
        self._found_card.setVisible(part)
        self._sides_card.setVisible(part)
        self._fit_title.setText("Size the stock to the part" if part else "Size the stock to the toolpath")
        self._fit_hint.setText(f"Adds {_SIDE_MARGIN:g} mm on every side and {_TOP_MARGIN:g} mm on top"
                               if part else "Just big enough for every cut, with the tool's radius")
        self._name_box.setVisible(part)
        self._save_btn.setVisible(part)

    def _gcode_program(self):
        """The simulated program on the current stock (cheap: no planning)."""
        g = self._gsim
        return gcode_sim.build(g["moves"], g["tools"], planner.Setup(**vars(self._setup)), g["path"].stem)

    def _show_gcode_paths(self):
        if self._view is None or self._gsim is None:
            return
        self._view.show_stock(self._setup.stock_size, self._setup.zero_xy, self._setup.zero_z == "top")
        self._view.show_toolpaths(self._gcode_program())
        self._update_view()

    def _simulate_gcode(self):
        program = self._gcode_program()
        notes = list(self._gsim["notes"])

        def work():
            checks = gcode_sim.check(program)
            checks.notes = notes
            return program, checks

        self._run("gsim", work)
        self._set_busy(True, "Checking the program…")

    def _on_gsim_done(self, result):
        self._program, self._checks = result
        self._gcode = ""
        if self._view is not None:
            self._view.show_toolpaths(self._program)
        self._fill_preview()
        self._go(3)

    def _open_file(self):
        # From step_files; a part picked on a USB stick is copied there
        # first, so it can be opened again once the stick is gone.
        path = FileBrowserDialog.get_open_path(
            self, file_manager.default_step_root(), title="Open STEP File",
            extensions=STEP_EXTENSIONS, confirm="Open", root_label="STEP Files",
            new_files=False,
        )
        if path is not None:
            self.open_step(path)

    def set_step_reader(self, reader):
        """A plugin's CAD kernel reader (PluginManager.cam_step_reader), or
        None: ncCam's own reader only. Kept by the main window, which sets
        it again when a plugin starts or stops and after a UI rebuild."""
        self._step_reader = reader

    def open_step(self, path):
        path = Path(path)
        self._file_label.setText(path.name)
        reader = getattr(self, "_step_reader", None)
        self._run("read", lambda: read_part(path, reader))
        self._set_busy(True, f"Reading {path.name}" + (" with the CAD kernel…" if reader else "…"))

    # -- a design from the Design section ----------------------------------

    def use_design(self, design):
        """The Design section's Send to ncCam: the design becomes the part
        (in the worker; a large plate takes a moment), then on to Stock &
        Zero."""
        cells = viewport_config.part_mesh_cells()  # Settings > 3D View smoothness
        self._run("design", lambda: design_geometry.to_ncam(design, cells))
        self._set_busy(True, "Preparing the design…")
        self._go(0)

    def _leave_gcode(self):
        if self._source != "step":
            self._source = "step"
            self._gsim = None
            self._program = None
            self._apply_source()

    def _on_design_done(self, result):
        self._leave_gcode()
        self._mesh = None  # no STEP mesh: the sides and Turn don't apply
        self._part, self._features = result
        self._program = None
        self._saved_path = None
        size = self._part.size
        self._file_label.setText(f"{self._part.mesh.name} (design)")
        self._part_info.setText(f"Design: {self._part.mesh.name} · {size[0]:g} × {size[1]:g} × {size[2]:g} mm")
        self._set_sides_enabled(False)
        if self._view is not None:
            self._view.clear()
        self._fit_stock()
        self._show_found()
        self._show_part()
        self._go(1)

    def _set_sides_enabled(self, on):
        for button in self._side_buttons.values():
            button.setEnabled(on)
            if not on:
                button.setChecked(False)
        self._turn_btn.setEnabled(on)

    def _on_read_done(self, mesh):
        self._leave_gcode()
        self._set_sides_enabled(True)
        self._mesh = mesh
        self._up, self._turns = (0.0, 0.0, 1.0), 0
        self._program = None
        self._saved_path = None
        if self._view is not None:
            self._view.clear()
        self._analyze(fit=True)

    def _set_up(self, direction):
        if self._mesh is None:
            return
        self._up = tuple(direction)
        self._turns = 0
        self._analyze(fit=True)

    def _turn(self):
        if self._mesh is None:
            return
        self._turns = (self._turns + 1) % 4
        self._analyze(fit=True)

    def _on_face_picked(self, index, normal):
        if self._mesh is None or self._stack.currentIndex() != 0:
            return
        face = self._mesh.faces[index] if index < len(self._mesh.faces) else None
        if face is None or face.kind != "plane":
            self._status.setText("Tap a flat face to put it on top.")
            return
        self._set_up(face.normal)

    def _analyze(self, fit=False):
        mesh, up, turns = self._mesh, self._up, self._turns

        def work():
            part = model.orient(mesh, up, turns)
            return part, model.analyze(part)

        self._run("analyze", work)
        self._set_busy(True, "Looking for pockets, holes and the outline…")
        self._fit_stock_next = fit

    def _on_analyze_done(self, result):
        self._part, self._features = result
        self._program = None
        size = self._part.size
        self._part_info.setText(f"{self._mesh.name} · {size[0]:g} × {size[1]:g} × {size[2]:g} mm")
        for name, direction in model.SIDES.items():
            self._side_buttons[name].setChecked(np.allclose(direction, self._up))
        if self._fit_stock_next or self._fit_btn.isChecked():
            self._fit_stock()
        self._show_found()
        self._show_part()
        self._go(self._stack.currentIndex())

    def _show_found(self):
        while self._found_layout.count():
            item = self._found_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for kind, text in model.describe(self._features):
            dot = QLabel()
            dot.setPixmap(_dot(NCCAM_FEATURE_COLORS[kind]))
            holder = QWidget()
            h = QHBoxLayout(holder)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(dot)
            h.addWidget(_label(text), stretch=1)
            self._found_layout.addWidget(holder)
        notes = list(self._part.mesh.warnings)
        if self._features.sloped_faces:
            notes.append("Sloped or curved faces (chamfers, fillets) aren't cut in 3D unless you "
                         "turn on “Finish sloped faces”; otherwise they are left as steps.")
        if self._features.undercut_faces:
            notes.append(f"{len(self._features.undercut_faces)} faces look down: a cut from the top "
                         "can't reach them. Try another side up.")
        self._model_notes.setText("\n".join(notes))

    def _face_colors(self):
        colors = {}
        f = self._features
        for hole in f.holes:
            for i in hole.faces:
                colors[i] = NCCAM_FEATURE_COLORS["hole"]
        for i in f.sloped_faces:
            colors[i] = NCCAM_FEATURE_COLORS["slope"]
        top = f.top
        for face in self._part.mesh.faces:
            if face.kind == "plane" and face.normal[2] > 0.999 and face.index not in colors:
                z = float(self._part.vertices[self._part.mesh.triangles[
                    self._part.mesh.triangle_face == face.index]][:, :, 2].mean())
                if z < top - 1e-3:
                    colors[face.index] = NCCAM_FEATURE_COLORS["pocket"]
        return colors

    def _outline_rings(self):
        f = self._features
        rings = heightmap.contours(f.filled.astype(float), f.grid, [0.5])
        return [np.column_stack([r, np.full(len(r), f.top + 0.05)]) for _, r in rings]

    def _show_part(self):
        if self._view is None or self._part is None:
            return
        self._view.set_part_rotation(self._part.rotation)
        offset = self._setup.part_offset(self._part.size)
        self._view.show_part(self._part.mesh, offset, self._face_colors(), self._outline_rings())
        self._show_stock()
        self._view.fit()
        self._update_view()

    # -- step 2: stock & zero ---------------------------------------------

    def _build_stock_step(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(_label("What are you cutting it from?",
                                f"color: {TEXT_STRONG}; font-size: 16px; font-weight: 700;"))
        layout.addWidget(_label("Pick the material: ncCam sets the speeds, feeds and depth of each pass.",
                                f"color: {TEXT_MUTED};", wrap=True))

        card, card_layout = _card()
        self._material_card = card
        card_layout.addWidget(_label("MATERIAL", _SECTION))
        grid = QGridLayout()
        grid.setSpacing(6)
        self._material_group = QButtonGroup(self)
        self._material_group.setExclusive(True)
        self._material_buttons = {}
        for i, m in enumerate(materials.MATERIALS):
            button = QToolButton()
            button.setText(f"{m.name}\n{m.hint}")
            button.setIcon(QIcon(_dot(NCCAM_MATERIAL_COLORS[m.key], 28)))
            button.setIconSize(QSize(28, 28))
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setCheckable(True)
            button.setStyleSheet(_CHOICE_STYLE)
            button.setMinimumHeight(84)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            button.clicked.connect(lambda _c=False, k=m.key: self._set_material(k))
            self._material_group.addButton(button)
            self._material_buttons[m.key] = button
            grid.addWidget(button, i // 3, i % 3)
        self._material_buttons[self._setup.material].setChecked(True)
        card_layout.addLayout(grid)
        layout.addWidget(card)

        card, card_layout = _card()
        row = QHBoxLayout()
        text = QVBoxLayout()
        self._fit_title = _label("Size the stock to the part", f"color: {TEXT_STRONG}; font-weight: 600;")
        text.addWidget(self._fit_title)
        self._fit_hint = _label(f"Adds {_SIDE_MARGIN:g} mm on every side and {_TOP_MARGIN:g} mm on top",
                                f"color: {TEXT_MUTED}; font-size: 12px;")
        text.addWidget(self._fit_hint)
        row.addLayout(text, stretch=1)
        self._fit_btn = QPushButton("On")
        self._fit_btn.setCheckable(True)
        self._fit_btn.setChecked(True)
        self._fit_btn.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
        self._fit_btn.setMinimumHeight(36)
        self._fit_btn.toggled.connect(self._on_fit_toggled)
        row.addWidget(self._fit_btn)
        card_layout.addLayout(row)
        sizes = QGridLayout()
        self._size_boxes = []
        for i, name in enumerate(("Width X", "Depth Y", "Thickness Z")):
            sizes.addWidget(_label(name, f"color: {TEXT_MUTED}; font-size: 12px;"), 0, i)
            box = _spin(0.0, 0.0, 5000.0)
            box.setEnabled(False)
            box.editingFinished.connect(self._on_size_edited)
            sizes.addWidget(box, 1, i)
            self._size_boxes.append(box)
        card_layout.addLayout(sizes)
        layout.addWidget(card)

        card, card_layout = _card()
        self._tabs_card = card
        row = QHBoxLayout()
        text = QVBoxLayout()
        text.addWidget(_label("Leave tabs to hold the part", f"color: {TEXT_STRONG}; font-weight: 600;"))
        text.addWidget(_label("They keep the part in place until you cut it free.",
                              f"color: {TEXT_MUTED}; font-size: 12px;"))
        row.addLayout(text, stretch=1)
        self._tabs_btn = QPushButton("On")
        self._tabs_btn.setCheckable(True)
        self._tabs_btn.setChecked(self._setup.tabs)
        self._tabs_btn.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
        self._tabs_btn.setMinimumHeight(36)
        self._tabs_btn.toggled.connect(self._on_tabs_changed)
        row.addWidget(self._tabs_btn)
        card_layout.addLayout(row)
        tab_row = QHBoxLayout()
        tab_row.addWidget(_label("Tabs", f"color: {TEXT_MUTED};"))
        minus = _button("−", lambda: self._step_tabs(-1), height=36)
        minus.setFixedWidth(44)
        self._tab_count = _label(str(self._setup.tab_count), f"color: {TEXT_STRONG}; font-size: 15px;")
        self._tab_count.setAlignment(Qt.AlignCenter)
        self._tab_count.setFixedWidth(30)
        plus = _button("+", lambda: self._step_tabs(1), height=36)
        plus.setFixedWidth(44)
        for w in (minus, self._tab_count, plus):
            tab_row.addWidget(w)
        tab_row.addSpacing(16)
        tab_row.addWidget(_label("Width", f"color: {TEXT_MUTED};"))
        self._tab_width = _spin(self._setup.tab_width, 1.0, 50.0, 1)
        self._tab_width.editingFinished.connect(self._on_tabs_changed)
        tab_row.addWidget(self._tab_width)
        tab_row.addWidget(_label("Height", f"color: {TEXT_MUTED};"))
        self._tab_height = _spin(self._setup.tab_height, 0.5, 50.0, 1)
        self._tab_height.editingFinished.connect(self._on_tabs_changed)
        tab_row.addWidget(self._tab_height)
        card_layout.addLayout(tab_row)
        layout.addWidget(card)

        card, card_layout = _card()
        card_layout.addWidget(_label("WHERE IS ZERO?", _SECTION))
        zero_row = QHBoxLayout()
        grid = QGridLayout()
        grid.setSpacing(4)
        self._zero_group = QButtonGroup(self)
        self._zero_group.setExclusive(True)
        self._zero_buttons = {}
        for iy in range(3):
            for ix in range(3):
                button = QToolButton()
                button.setCheckable(True)
                button.setText("●")
                button.setToolTip(_ZERO_NAMES[iy][ix])
                button.setStyleSheet(_CHOICE_STYLE)
                button.setFixedSize(44, 36)
                button.clicked.connect(lambda _c=False, x=ix, y=iy: self._set_zero(x, y))
                self._zero_group.addButton(button)
                self._zero_buttons[(ix, iy)] = button
                grid.addWidget(button, 2 - iy, ix)  # back row on top, as seen from the front
        zero_row.addLayout(grid)
        zero_text = QVBoxLayout()
        self._zero_label = _label("", f"color: {TEXT_COLOR};", wrap=True)
        zero_text.addWidget(self._zero_label)
        zero_text.addWidget(_label("Or tap one of the points on the stock in the 3D view.",
                                   f"color: {TEXT_MUTED}; font-size: 12px;", wrap=True))
        z_row = QHBoxLayout()
        self._z_group = QButtonGroup(self)
        self._z_group.setExclusive(True)
        self._z_buttons = {}
        for key, text in (("top", "Z0 on top of the stock"), ("bed", "Z0 on the bed")):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
            button.setMinimumHeight(36)
            button.clicked.connect(lambda _c=False, k=key: self._set_zero_z(k))
            self._z_group.addButton(button)
            self._z_buttons[key] = button
            z_row.addWidget(button)
        zero_text.addLayout(z_row)
        zero_row.addLayout(zero_text, stretch=1)
        card_layout.addLayout(zero_row)
        layout.addWidget(card)
        layout.addStretch(1)
        self._sync_zero()
        return page

    def _set_material(self, key):
        self._setup.material = key
        self._program = None

    def _fit_stock(self):
        if self._source == "gcode" and self._gsim is not None:
            fitted = gcode_sim.fit_setup(self._gsim["moves"], self._gsim["tools"], self._setup)
            self._setup.stock_size = fitted.stock_size
            self._setup.zero_xy, self._setup.zero_z = fitted.zero_xy, fitted.zero_z
            self._sync_zero()
        elif self._part is None:
            return
        else:
            self._setup.stock_size = planner.fit_stock(self._part.size, _SIDE_MARGIN, _TOP_MARGIN)
        self._set_sizes(self._setup.stock_size)

    def stock_size(self):
        """The stock set in the Stock step, (W, D, H) mm, or None while
        there is none (the Zones page's vise takes it)."""
        size = tuple(float(v) for v in self._setup.stock_size)
        return size if all(v > 0 for v in size) else None

    def _set_sizes(self, size):
        for box, value in zip(self._size_boxes, size):
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)

    def _on_fit_toggled(self, on):
        self._fit_btn.setText("On" if on else "Off")
        for box in self._size_boxes:
            box.setEnabled(not on)
        if on:
            self._fit_stock()
            self._stock_changed()

    def _on_size_edited(self):
        if self._part is None and self._gsim is None:
            return
        size = [box.value() for box in self._size_boxes]
        # Never smaller than the part (a program's stock: any size, the
        # checks say when cuts fall outside it).
        floor = self._part.size if self._part is not None else (1.0, 1.0, 1.0)
        size = [max(v, float(p)) for v, p in zip(size, floor)]
        for box, value in zip(self._size_boxes, size):
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)
        if tuple(size) != tuple(self._setup.stock_size):
            self._setup.stock_size = tuple(size)
            self._stock_changed()

    def _stock_changed(self):
        self._program = None
        if self._source == "gcode":
            self._show_gcode_paths()
            return
        self._show_part()

    def _on_tabs_changed(self, *_args):
        self._setup.tabs = self._tabs_btn.isChecked()
        self._tabs_btn.setText("On" if self._setup.tabs else "Off")
        self._setup.tab_width = self._tab_width.value()
        self._setup.tab_height = self._tab_height.value()
        self._program = None

    def _step_tabs(self, delta):
        self._setup.tab_count = max(1, min(12, self._setup.tab_count + delta))
        self._tab_count.setText(str(self._setup.tab_count))
        self._program = None

    def _set_zero(self, ix, iy):
        self._setup.zero_xy = (ix, iy)
        self._program = None
        self._sync_zero()
        self._show_stock()

    def _on_zero_picked(self, ix, iy):
        if self._stack.currentIndex() == 1:
            self._set_zero(ix, iy)

    def _set_zero_z(self, key):
        self._setup.zero_z = key
        self._program = None
        self._sync_zero()
        self._show_stock()

    def _sync_zero(self):
        ix, iy = self._setup.zero_xy
        self._zero_buttons[(ix, iy)].setChecked(True)
        self._z_buttons[self._setup.zero_z].setChecked(True)
        where = _ZERO_NAMES[iy][ix]
        where = "centre" if where == "centre" else (where + (" corner" if " " in where else " edge centre"))
        self._zero_label.setText(f"X Y zero: <b>{where}</b> of the stock")

    def _show_stock(self):
        if self._source == "gcode":
            self._show_gcode_paths()
            return
        if self._view is None or self._part is None:
            return
        self._view.show_stock(self._setup.stock_size, self._setup.zero_xy, self._setup.zero_z == "top")
        self._update_view()

    # -- step 3: operations ----------------------------------------------

    def _build_operations_step(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(_label("Here's the plan", f"color: {TEXT_STRONG}; font-size: 16px; font-weight: 700;"))
        layout.addWidget(_label("Tools come from the tool table. Change any of them, or just continue.",
                                f"color: {TEXT_MUTED};", wrap=True))
        self._ops_layout = QVBoxLayout()
        self._ops_layout.setSpacing(6)
        layout.addLayout(self._ops_layout)

        card, card_layout = _card()
        card_layout.addWidget(_label("FINISH", _SECTION))
        row = QHBoxLayout()
        self._quality_group = QButtonGroup(self)
        self._quality_group.setExclusive(True)
        self._quality_buttons = {}
        for q in materials.QUALITIES:
            button = QPushButton(q)
            button.setCheckable(True)
            button.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
            button.setMinimumHeight(36)
            button.clicked.connect(lambda _c=False, q=q: self._set_quality(q))
            self._quality_group.addButton(button)
            self._quality_buttons[q] = button
            row.addWidget(button)
        self._quality_buttons[self._setup.quality].setChecked(True)
        card_layout.addLayout(row)
        self._quality_hint = _label("", f"color: {TEXT_MUTED};", wrap=True)
        card_layout.addWidget(self._quality_hint)
        layout.addWidget(card)

        card, card_layout = _card()
        card_layout.addWidget(_label("TOOLS FOR THIS JOB", _SECTION))
        self._job_tools = _label("", f"color: {TEXT_COLOR};", wrap=True)
        card_layout.addWidget(self._job_tools)
        layout.addWidget(card)
        self._ops_notes = _label("", f"color: {STATUS_MID};", wrap=True)
        layout.addWidget(self._ops_notes)
        layout.addStretch(1)
        self._set_quality(self._setup.quality)
        return page

    def _set_quality(self, quality):
        self._setup.quality = quality
        self._program = None
        _, allowance = {"Fast": (0, 0.0), "Balanced": (0, 0.2), "Smooth": (0, 0.2)}[quality]
        self._quality_hint.setText({
            "Fast": "Wider passes, no finishing pass: quickest, rougher walls.",
            "Balanced": f"Leaves {allowance:g} mm on the walls, then a clean finishing pass.",
            "Smooth": f"Narrow passes and {allowance:g} mm left for a finishing pass: the best walls.",
        }[quality])
        self._refresh_operation_rows()

    def _refresh_operations(self, keep):
        if self._features is None:
            return
        tools = self._tools()
        key = (id(self._part), tuple(self._setup.stock_size), self._setup.tabs, self._setup.tab_count)
        fresh = planner.default_operations(self._features, self._part.size, self._setup, tools)
        if keep and self._ops_for is not None and self._ops_for[0] == key[0]:
            old = {o.key: o for o in self._operations}
            numbers = {t.number for t in tools}
            for op in fresh:
                if op.key in old:
                    op.enabled = old[op.key].enabled
                    if old[op.key].tool in numbers:
                        op.tool = old[op.key].tool
        self._operations = fresh
        self._ops_for = key
        self._refresh_operation_rows()

    def _refresh_operation_rows(self):
        if not hasattr(self, "_ops_layout"):
            return
        while self._ops_layout.count():
            item = self._ops_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        tools = self._tools()
        by_number = {t.number: t for t in tools}
        for op in self._operations:
            self._ops_layout.addWidget(self._operation_row(op, tools, by_number))
        if not self._operations:
            self._ops_layout.addWidget(_label("Open a part first.", f"color: {TEXT_MUTED};"))
        used = []
        for op in self._operations:
            t = by_number.get(op.tool)
            if op.enabled and t is not None and t not in used:
                used.append(t)
        self._job_tools.setText("\n".join(t.label for t in used) or "No tool chosen yet.")
        notes = []
        if not tools:
            notes.append("The tool table has no tool with a diameter. Add your end mills on the Tools page.")
        if self._features is not None and self._features.sloped_faces:
            # Faces a chamfer row cuts (with a V-bit chosen) aren't left.
            chamfered = {f for o in self._operations if o.enabled and o.tool is not None
                         for c in o.chamfers for f in c.faces}
            if set(self._features.sloped_faces) - chamfered:
                notes.append("Sloped or curved faces (fillets, chamfers without a V-bit) are left as "
                             "steps unless “Finish sloped faces” is on.")
        self._ops_notes.setText("\n".join(notes))
        if hasattr(self, "_next_btn"):  # not yet while the page is built
            self._next_btn.setEnabled(self._can_go_next())

    def _operation_row(self, op, tools, by_number):
        frame, layout = _card()
        layout.setContentsMargins(10, 8, 10, 8)
        row = QHBoxLayout()
        dot = QLabel()
        dot.setPixmap(_dot(NCCAM_FEATURE_COLORS.get(op.color, BORDER), 16))
        row.addWidget(dot)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(_label(op.title, f"color: {TEXT_STRONG}; font-weight: 600; font-size: 14px;"))
        text.addWidget(_label(op.detail, f"color: {TEXT_MUTED}; font-size: 12px;"))
        tool = by_number.get(op.tool)
        if tool is not None:
            if op.chamfers:
                cut = planner.chamfer_cutting(self._setup.material, tool, op.chamfers,
                                              self._setup.quality, self._limits)
            else:
                cut = materials.cutting(self._setup.material, tool, self._setup.quality, self._limits)
            text.addWidget(_label(cut.summary(), f"color: {TEXT_MUTED}; font-size: 12px;"))
        row.addLayout(text, stretch=1)
        combo = QComboBox()
        combo.setStyleSheet(COMBO_STYLE)
        combo.setMinimumHeight(36)
        combo.setMinimumWidth(240)
        combo.addItem("No tool", None)
        chamfer_row = op.key.startswith("chamfers:")
        for t in tools:
            # V-bits only cut chamfers, and chamfers only V-bits.
            if (t.kind == "vbit") != chamfer_row:
                continue
            combo.addItem(f"{t.label}  (Ø{t.diameter:g})", t.number)
        index = combo.findData(op.tool)
        combo.setCurrentIndex(max(0, index))
        combo.currentIndexChanged.connect(lambda _i, o=op, c=combo: self._set_op_tool(o, c.currentData()))
        row.addWidget(combo)
        toggle = QPushButton("On" if op.enabled else "Off")
        toggle.setCheckable(True)
        toggle.setChecked(op.enabled)
        toggle.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
        toggle.setMinimumHeight(36)
        toggle.toggled.connect(lambda on, o=op, b=toggle: self._set_op_enabled(o, on, b))
        row.addWidget(toggle)
        layout.addLayout(row)
        return frame

    def _set_op_tool(self, op, number):
        op.tool = number
        self._program = None
        QTimer.singleShot(0, self._refresh_operation_rows)

    def _set_op_enabled(self, op, on, button):
        op.enabled = on
        button.setText("On" if on else "Off")
        self._program = None
        QTimer.singleShot(0, self._refresh_operation_rows)

    def _make_toolpaths(self):
        part, features, setup = self._part, self._features, planner.Setup(**vars(self._setup))
        operations = [planner.Operation(**vars(o)) for o in self._operations]
        tools, limits = self._tools(), self._limits
        material = materials.MATERIAL_BY_KEY[setup.material].name
        # The ticket _run is about to give this job: a newer request
        # (another tap on Make toolpaths) stops this one early.
        mine = self._tickets.get("plan", 0) + 1

        def cancelled():
            return self._tickets.get("plan") != mine

        def work():
            program = planner.plan(part, features, setup, operations, tools, limits, cancelled)
            if not program.paths:
                raise ValueError("No toolpath: turn on at least one operation with a tool.")
            text = gcode.write(program, material)
            checks = simulate.run_checks(program, features.heights, features.grid, program.part_offset)
            return program, text, checks

        self._run("plan", work)
        self._set_busy(True, "Making toolpaths…")

    def _on_plan_done(self, result):
        self._program, self._gcode, self._checks = result
        self._saved_path = None
        if self._view is not None:
            self._view.show_toolpaths(self._program)
        self._fill_preview()
        self._go(3)

    # -- step 4: preview & load -------------------------------------------

    def _build_preview_step(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(_label("Ready to cut", f"color: {TEXT_STRONG}; font-size: 16px; font-weight: 700;"))
        layout.addWidget(_label("Watch the cut play through in the 3D view. When it looks right, load it.",
                                f"color: {TEXT_MUTED};", wrap=True))
        card, card_layout = _card()
        stats = QHBoxLayout()
        self._stats = []
        for caption in ("Run time", "Tools", "Tool changes"):
            box = QVBoxLayout()
            value = _label("–", f"color: {TEXT_STRONG}; font-size: 20px; font-weight: 700;")
            box.addWidget(value)
            box.addWidget(_label(caption, f"color: {TEXT_MUTED}; font-size: 12px;"))
            stats.addLayout(box)
            self._stats.append(value)
        card_layout.addLayout(stats)
        layout.addWidget(card)

        card, card_layout = _card()
        bar_row = QHBoxLayout()
        self._play_btn = _button("Play", self._toggle_play, PLAY_BUTTON_STYLE + WIDE_BUTTON_PADDING)
        self._play_btn.setFixedWidth(90)
        bar_row.addWidget(self._play_btn)
        self._bar = _OpBar()
        self._bar.seek.connect(self._seek)
        bar_row.addWidget(self._bar, stretch=1)
        card_layout.addLayout(bar_row)
        info_row = QHBoxLayout()
        self._play_info = _label("", f"color: {TEXT_MUTED}; font-size: 12px;")
        info_row.addWidget(self._play_info, stretch=1)
        self._play_time = _label("", f"color: {TEXT_MUTED}; font-size: 12px;")
        info_row.addWidget(self._play_time)
        card_layout.addLayout(info_row)
        speed_row = QHBoxLayout()
        self._speed_group = QButtonGroup(self)
        self._speed_group.setExclusive(True)
        self._speed = "Normal"
        for name in _SPEEDS:
            button = QPushButton(name)
            button.setCheckable(True)
            button.setChecked(name == self._speed)
            button.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
            button.setMinimumHeight(34)
            button.clicked.connect(lambda _c=False, n=name: setattr(self, "_speed", n))
            self._speed_group.addButton(button)
            speed_row.addWidget(button)
        speed_row.addStretch(1)
        # The part is always shown; the simulated stock by default, so the
        # playback shows the material being removed.
        self._show_paths_btn = QPushButton("Toolpaths")
        self._show_stock_btn = QPushButton("Stock")
        for button in (self._show_paths_btn, self._show_stock_btn):
            button.setCheckable(True)
            button.setChecked(button is self._show_stock_btn)
            button.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
            button.setMinimumHeight(34)
            button.toggled.connect(lambda _on: self._update_view())
            speed_row.addWidget(button)
        speed_row.addWidget(_button("End", self._to_end, height=34))
        card_layout.addLayout(speed_row)
        layout.addWidget(card)

        card, card_layout = _card()
        card_layout.addWidget(_label("CHECKED", _SECTION))
        self._checks_layout = QVBoxLayout()
        self._checks_layout.setSpacing(4)
        card_layout.addLayout(self._checks_layout)
        layout.addWidget(card)

        card, card_layout = _card()
        self._name_box = QWidget()
        name_row = QHBoxLayout(self._name_box)
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.addWidget(_label("nc_files/ncCam/", f"color: {TEXT_MUTED};"))
        self._name_edit = QLineEdit()
        self._name_edit.setStyleSheet(_FIELD_STYLE)
        self._name_edit.setMinimumHeight(36)
        name_row.addWidget(self._name_edit, stretch=1)
        self._lines_label = _label("", f"color: {TEXT_MUTED};")
        name_row.addWidget(self._lines_label)
        card_layout.addWidget(self._name_box)
        buttons = QHBoxLayout()
        self._save_btn = _button("Save to nc_files", self._save)
        buttons.addWidget(self._save_btn)
        buttons.addStretch(1)
        buttons.addWidget(_button("Load into the Machine", self._load,
                                  PLAY_BUTTON_STYLE + WIDE_BUTTON_PADDING))
        card_layout.addLayout(buttons)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _check_lines(self):
        """[(level, text)]: level ok, info or warn."""
        if self._source == "gcode":
            return gcode_sim.check_lines(self._program, self._checks, self._limits,
                                         interpreter=gcode_interp.gcode is not None)
        program, checks, setup = self._program, self._checks, self._setup
        lines = []
        if checks.rapid_hits:
            title, (x, y, z) = checks.rapid_hits[0]
            lines.append(("warn", f"{len(checks.rapid_hits)} fast moves go through the material "
                                  f"(first in “{title}”)."))
        else:
            lines.append(("ok", "No fast moves through the material."))
        if checks.gouge_cells:
            lines.append(("warn", f"The tool cuts up to {checks.gouge_depth:.2f} mm into the part "
                                  "somewhere: check the toolpaths."))
        else:
            lines.append(("ok", "The part is never cut deeper than the model."))
        travel = self._limits.travel
        if travel:
            span = [hi - lo for lo, hi in travel]
            (_, _), (_, _), (zlo, zhi) = gcode.extents(program)
            fits = (setup.stock_size[0] <= span[0] and setup.stock_size[1] <= span[1]
                    and zhi - zlo <= span[2])
            lines.append(("ok", "The stock fits inside the machine's travel.") if fits else
                         ("warn", "The stock or the program's height is larger than the machine's travel."))
        unknown = []
        for path in program.paths:
            depth = setup.stock_size[2] - min(float(s.points[:, 2].min()) for s in path.segments)
            if path.tool.cut_length is None:
                unknown.append(path.tool)
            elif depth > path.tool.cut_length + 1e-6:
                lines.append(("warn", f"T{path.tool.number} cuts {depth:.1f} mm deep, more than its "
                                      f"{path.tool.cut_length:g} mm cutting length."))
        if unknown:
            lines.append(("info", "Some tools have no cutting length (set their bit on the Tools "
                                  "page, or add e.g. “CL22” to the name), so their depth isn't checked."))
        if any(p.key == "outline" for p in program.paths):
            tabs = f", with {setup.tab_count} tabs" if setup.tabs else ", without tabs"
            lines.append(("ok", f"The cut-out goes {setup.overcut:g} mm into the spoilboard{tabs}."))
        for ok, text in program.notes:
            lines.append(("ok" if ok else "info", text))
        lines.append(("info", f"Zero: {gcode.zero_label(setup)}. Set it on the machine before you run."))
        return lines

    def _fill_preview(self):
        program = self._program
        self._stats[0].setText(f"{max(1, round(program.run_time(self._limits) / 60))} min")
        self._stats[1].setText(str(len(program.tools())))
        self._stats[2].setText(str(program.tool_changes()))
        while self._checks_layout.count():
            item = self._checks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        colors = {"ok": STATUS_DOT_ACTIVE, "info": ACCENT, "warn": STATUS_HIGH}
        marks = {"ok": "✓", "info": "i", "warn": "!"}
        for level, text in self._check_lines():
            holder = QWidget()
            h = QHBoxLayout(holder)
            h.setContentsMargins(0, 0, 0, 0)
            mark = _label(marks[level], f"color: {colors[level]}; font-weight: 700; font-size: 15px;")
            mark.setFixedWidth(18)
            h.addWidget(mark)
            h.addWidget(_label(text, wrap=True), stretch=1)
            self._checks_layout.addWidget(holder)
        if self._source == "step":
            self._name_edit.setText(f"{program.name}.ngc")
            self._lines_label.setText(f"{self._gcode.count(chr(10)):,} lines")
        self._prepare_play()

    # playback

    def _prepare_play(self):
        """Every move with its start time, and a fresh stock to cut."""
        program, limits = self._program, self._limits
        moves, spans = [], []
        t = 0.0
        current_tool = None
        for path in program.paths:
            start = t
            if path.tool.number != current_tool:
                current_tool = path.tool.number
            for seg in path.segments:
                pts = seg.points
                lengths = np.linalg.norm(np.diff(pts, axis=0), axis=1)
                rate = limits.rapid if seg.rapid else max(1.0, seg.feed)
                times = t + np.concatenate([[0.0], np.cumsum(lengths)]) * 60.0 / rate
                moves.append((path, seg.rapid, pts, times))
                t = float(times[-1])
            spans.append((start, t, NCCAM_FEATURE_COLORS.get(path.color, BORDER)))
        # The grid from Settings > 3D View > ncCam Simulation Detail (the
        # checks keep their own, fixed one).
        cells, min_cell = viewport_config.sim_detail()
        stock = simulate.Stock(program.stock_size, simulate.sim_cell(program.stock_size, cells, min_cell))
        self._play = {"moves": moves, "total": t, "now": 0.0, "index": 0, "point": 0, "stock": stock}
        self._bar.set_spans(spans, t)
        if self._view is not None:
            # The part on the simulation's grid: the view draws the stock
            # only where material is left above it, and the real part
            # everywhere else.
            part_heights = None
            if self._features is not None:
                part_heights = simulate.part_on_grid(
                    self._features.heights, self._features.grid, program.part_offset, stock.grid)
            self._view.show_simulation(stock, NCCAM_STOCK_COLOR, part_heights)
            first = moves[0] if moves else None
            self._view.show_tool(first[2][0] if first else None, first[0].tool if first else None)
        self._update_play_labels()

    def _advance_to(self, target, budget=None):
        """Cut the stock up to program time `target`. With a `budget`
        (seconds), stop after the move that runs past it: the playback then
        goes slower than asked rather than freezing the screen."""
        play = self._play
        moves = play["moves"]
        tool_pos = None
        deadline = time.perf_counter() + budget if budget else None
        while play["index"] < len(moves):
            path, rapid, pts, times = moves[play["index"]]
            j0 = play["point"]
            if times[-1] <= target:
                if not rapid:
                    play["stock"].cut(pts[j0:], path.tool)
                play["index"] += 1
                play["point"] = 0
                tool_pos = pts[-1]
                if deadline is not None and time.perf_counter() > deadline:
                    play["now"] = float(times[-1])
                    return tool_pos
                continue
            j1 = int(np.searchsorted(times, target, side="right")) - 1
            j1 = max(j1, j0)
            seg_t = (target - times[j1]) / max(1e-9, times[min(j1 + 1, len(times) - 1)] - times[j1])
            nxt = pts[min(j1 + 1, len(pts) - 1)]
            tool_pos = pts[j1] + (nxt - pts[j1]) * min(1.0, max(0.0, seg_t))
            if not rapid:
                play["stock"].cut(np.vstack([pts[j0:j1 + 1], tool_pos]), path.tool)
            play["point"] = j1
            break
        play["now"] = min(target, play["total"])
        return tool_pos

    def _current_path(self):
        play = self._play
        if not play["moves"]:
            return None
        return play["moves"][min(play["index"], len(play["moves"]) - 1)][0]

    def _update_play_labels(self):
        play = self._play
        path = self._current_path()
        if path is not None:
            n = self._program.paths.index(path) + 1
            self._play_info.setText(f"Step {n} of {len(self._program.paths)} · {path.title} · T{path.tool.number}")
        self._play_time.setText(f"{_duration(play['now'])} / {_duration(play['total'])}")
        self._bar.set_now(play["now"])

    def _toggle_play(self):
        if self._play is None:
            return
        if self._timer.isActive():
            self._stop_play()
            return
        if self._play["now"] >= self._play["total"]:
            self._prepare_play()
        self._timer.start()
        self._play_btn.setText("Pause")

    def _stop_play(self):
        self._timer.stop()
        if hasattr(self, "_play_btn"):
            self._play_btn.setText("Play")
        # Stopped: the smooth stock surface (too slow to build every frame).
        if self._play is not None and self._view is not None:
            self._view.update_simulation(self._play["stock"], smooth=True)

    def _tick(self):
        play = self._play
        if play is None:
            self._stop_play()
            return
        target = play["now"] + _SPEEDS[self._speed] * _TICK_MS / 1000.0
        pos = self._advance_to(target, budget=_TICK_MS / 1000.0 * 0.6)
        self._show_play_state(pos)
        if play["now"] >= play["total"]:
            self._stop_play()

    def _show_play_state(self, pos):
        if self._view is not None:
            self._view.update_simulation(self._play["stock"], smooth=not self._timer.isActive())
            path = self._current_path()
            if pos is not None and path is not None:
                self._view.show_tool(pos, path.tool)
        self._update_play_labels()

    def _seek(self, target):
        if self._play is None:
            return
        if target < self._play["now"]:
            self._prepare_play()
        self._show_play_state(self._advance_to(target))

    def _to_end(self):
        if self._play is not None:
            self._stop_play()
            self._seek(self._play["total"])

    # save / load

    def _target_path(self):
        try:
            name = file_manager.validate_name(self._name_edit.text())
        except ValueError as exc:
            show_error(self, "Save", str(exc))
            return None
        if not file_manager.is_gcode(name):
            name += file_manager.DEFAULT_EXTENSION
        root = file_manager.default_nc_root()
        folder = root / "ncCam"
        folder.mkdir(parents=True, exist_ok=True)
        return file_manager.ensure_inside(root, folder / name)

    def _save(self, quiet=False):
        if self._program is None:
            return None
        path = self._target_path()
        if path is None:
            return None
        if path.exists() and path != self._saved_path and not ask_confirm(
            self, "Save", f"“{path.name}” already exists. Replace it?",
            confirm="Replace", cancel="Cancel", destructive=True,
        ):
            return None
        tmp = path.with_name(path.name + ".tmp")
        try:
            tmp.write_text(self._gcode, encoding="ascii", errors="replace")
            os.replace(tmp, path)
        except OSError as exc:
            show_error(self, "Save", f"Could not save {path.name}: {exc.strerror or exc}")
            return None
        self._saved_path = path
        if not quiet:
            show_info(self, "Save", f"Saved: nc_files/ncCam/{path.name}")
        return path

    def _load(self):
        if self._program is None:
            return
        warnings = [text for level, text in self._check_lines() if level == "warn"]
        if warnings and not ask_confirm(
            self, "Load", "The checks found problems:\n\n" + "\n".join(warnings) + "\n\nLoad anyway?",
            confirm="Load", cancel="Cancel", destructive=True,
        ):
            return
        if self._source == "gcode":
            # The simulated file as it is: nothing to save.
            self.loadRequested.emit(str(self._gsim["path"]))
            return
        path = self._save(quiet=True)
        if path is not None:
            self.loadRequested.emit(str(path))

    # -- for the main window and the tests --------------------------------

    def shutdown(self):
        """Before the page is deleted (theme rebuild): stop the playback
        and make any planning still running stop and be ignored."""
        self._stop_play()
        for job in list(self._tickets):
            self._tickets[job] += 1

    def current_step(self):
        return self._stack.currentIndex()

    def operations(self):
        return list(self._operations)

    def program(self):
        return self._program

    def source(self):
        return self._source

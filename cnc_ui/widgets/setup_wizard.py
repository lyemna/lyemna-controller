# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The machine setup wizard: the machine described step by step (type,
connection, travel, motors, switches, homing, spindle, probe, safety),
drawn in 3D as it is described, then written as a LinuxCNC
configuration (machine_setup/store.py) the controller starts with.

A modal dialog over the main window, so its values are buttons that ask
in a prompt with its own keyboard (as the tool library's dialogs; none
in the Desktop layout). It
edits a plain profile dict (machine_setup/profile.py), checked at every
step for the 3D view and in full on Review; nothing is written before
Write, and the wizard never moves the machine. See
docs/dev/machine-setup.md."""

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..machine_setup import bus_scan, generate, scales, store
from ..machine_setup import ini_import
from ..machine_setup import profile as prof
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_STYLE,
    CHECKBOX_STYLE,
    COMBO_STYLE,
    STATUS_HIGH,
    STATUS_MID,
    TEXT_COLOR,
    TEXT_MUTED,
    TOGGLE_STYLE,
)
from .machine_preview import MachinePreview
from .message_dialog import FramelessDialog, ask_choice, ask_confirm, ask_text, dialog_button, show_error, \
    show_info, title_label

STEPS = (
    ("machine", "Machine"),
    ("connection", "Connection"),
    ("travel", "Travel"),
    ("motors", "Motors"),
    ("switches", "Switches"),
    ("homing", "Homing"),
    ("spindle", "Spindle"),
    ("probe", "Probe / TLS"),
    ("safety", "Safety"),
    ("review", "Review"),
)
# What the 3D view shows on each step: (parts highlighted, motion).
_VIEW = {
    "machine": ("", "still"), "connection": ("motor", "still"), "travel": ("travel", "sweep"),
    "motors": ("motor", "sweep"), "switches": ("switch", "still"), "homing": ("switch", "home"),
    "spindle": ("tool", "still"), "probe": ("tool", "still"), "safety": ("", "still"),
    "review": ("", "sweep"),
}
TERMINAL_TYPES = ("EK1100", "EL1004", "EL1008", "EL1018", "EL1809", "EL2004", "EL2008", "EL2809",
                  "EL3062", "EL3164", "EL4002", "EL4004", "EL4032")
_PAGE_WIDTH = 640
_EXAMPLE_INI = store.app_dir() / "lyemna_machine.ini"
_VALUE_STYLE = BUTTON_STYLE + " QPushButton { text-align: right; padding: 2px 10px; font-size: 13px; }"
_HEADING = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px; background: transparent;"
_TEXT = f"color: {TEXT_COLOR}; background: transparent;"
_HINT = f"color: {TEXT_MUTED}; font-size: 12px; background: transparent;"
_OTHER = "__other__"


def _fmt(value, decimals=3):
    text = f"{value:.{decimals}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _parse_number(text, low, high, integer=False):
    try:
        value = float(text.replace(",", ".").strip())
    except ValueError:
        raise ValueError("A number, please.") from None
    if value != value or not low <= value <= high:
        raise ValueError(f"From {_fmt(low)} to {_fmt(high)}.")
    if integer:
        if value != int(value):
            raise ValueError("A whole number, please.")
        return int(value)
    return value


def _parse_pin(text):
    text = text.strip()
    if not prof._PIN.match(text):              # noqa: SLF001 - the profile's own pin rule
        raise ValueError("A HAL pin name: letters, digits and . _ -")
    return text


class SetupWizard(FramelessDialog):
    """exec() it; after Accepted, `written` is the ini written and
    `start` what the user chose: "now", "next" or "" (not to start)."""

    SEE_THROUGH = False   # it holds a 3D view (FramelessDialog.SEE_THROUGH)

    def __init__(self, parent=None, profile=None, notes=(), preview=True, can_start_now=False):
        super().__init__(parent, "Machine setup")
        self.data = prof.copy_of(profile) if profile else prof.defaults()
        self.notes = list(notes)
        self.written = None
        self.start = ""
        self._can_start_now = can_start_now
        self._step = 0
        host = parent.window() if parent is not None else None
        width = min(1840, (host.width() if host else 1910) - 40)
        height = min(960, (host.height() if host else 1010) - 30)
        self.panel.setFixedSize(max(1000, width), max(640, height))

        layout = self.panel_layout
        layout.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(title_label("Machine setup"))
        header.addSpacing(16)
        self._chips = []
        for n, (_key, title) in enumerate(STEPS):
            chip = QPushButton(f"{n + 1}  {title}")
            chip.setCheckable(True)
            chip.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 4px 10px; font-size: 12px; }")
            chip.setMinimumHeight(34)
            chip.clicked.connect(lambda _c=False, i=n: self.go(i))
            header.addWidget(chip)
            self._chips.append(chip)
        header.addStretch(1)
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        self.preview = MachinePreview(self, animate=preview)
        self.preview.setMinimumWidth(320)
        body.addWidget(self.preview, stretch=1)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFixedWidth(_PAGE_WIDTH + 24)
        self._scroll.setStyleSheet(f"QScrollArea {{ border: 1px solid {BORDER}; border-radius: 6px; }}")
        body.addWidget(self._scroll)
        layout.addLayout(body, stretch=1)

        footer = QHBoxLayout()
        self._status = QLabel("")
        self._status.setStyleSheet(_HINT)
        footer.addWidget(self._status, stretch=1)
        cancel = dialog_button("Cancel", "reject")
        cancel.clicked.connect(self._cancel)
        footer.addWidget(cancel)
        self._back = dialog_button("Back", "reject")
        self._back.clicked.connect(lambda: self.go(self._step - 1))
        footer.addWidget(self._back)
        self._next = dialog_button("Next", "accept")
        self._next.clicked.connect(self._on_next)
        footer.addWidget(self._next)
        layout.addLayout(footer)

        self.preview.set_profile(self.data)
        self.go(0)

    # -- navigation ----------------------------------------------------------------

    def step_key(self):
        return STEPS[self._step][0]

    def go(self, index):
        index = max(0, min(len(STEPS) - 1, index))
        self._step = index
        for n, chip in enumerate(self._chips):
            chip.setChecked(n == index)
        self._back.setEnabled(index > 0)
        self._next.setText("Write" if index == len(STEPS) - 1 else "Next")
        self._build_page()

    def _on_next(self):
        if self._step < len(STEPS) - 1:
            self.go(self._step + 1)
        else:
            self._write()

    def _cancel(self):
        if ask_confirm(self, "Machine setup", "Leave the setup? Nothing has been written.", "Leave", "Stay"):
            self.preview.shutdown()
            self.reject()

    def _build_page(self):
        old = self._scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        page = QWidget()
        page.setMaximumWidth(_PAGE_WIDTH + 20)
        self._page = QVBoxLayout(page)
        self._page.setContentsMargins(14, 12, 14, 14)
        self._page.setSpacing(8)
        key = self.step_key()
        getattr(self, f"_page_{key}")()
        self._page.addStretch(1)
        self._scroll.setWidget(page)
        role, motion = _VIEW[key]
        self.preview.set_focus(role, caption=STEPS[self._step][1])
        self.preview.set_motion(motion)
        self._update_status()

    def _changed(self, rebuild=False):
        """A value changed: the 3D view follows; `rebuild` builds the step
        again (a choice that changes which fields there are)."""
        self.preview.set_profile(self.data)
        if rebuild:
            self._build_page()
        else:
            self._update_status()

    def _update_status(self):
        try:
            problems = prof.problems(prof.clean(self.data))
        except prof.ProfileError as exc:
            self._status.setText(f"⚠ {exc}")
            self._status.setStyleSheet(f"color: {STATUS_HIGH}; font-size: 12px; background: transparent;")
            return
        errors = [t for level, t in problems if level == "error"]
        self._status.setText(f"⚠ {errors[0]}" if errors else f"{self.data['name']}: "
                             f"{prof.TYPES[self.data['type']]['title']}, {prof.coordinates(self.data)}")
        self._status.setStyleSheet((f"color: {STATUS_MID};" if errors else f"color: {TEXT_MUTED};")
                                   + " font-size: 12px; background: transparent;")

    # -- field helpers -------------------------------------------------------------------

    def _heading(self, text):
        label = QLabel(text.upper())
        label.setStyleSheet(_HEADING)
        self._page.addSpacing(6)
        self._page.addWidget(label)

    def _hint(self, text, style=_HINT):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(style)
        self._page.addWidget(label)
        return label

    def _grid(self):
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        self._page.addLayout(grid)
        return grid

    def _row(self, grid, label, *widgets):
        row = grid.rowCount()
        text = QLabel(label)
        text.setStyleSheet(_TEXT)
        text.setWordWrap(True)
        grid.addWidget(text, row, 0)
        for col, widget in enumerate(widgets, 1):
            grid.addWidget(widget, row, col)
        return row

    def _number(self, title, get, put, unit="", low=-1e6, high=1e6, decimals=3, integer=False, rebuild=False):
        btn = QPushButton(f"{_fmt(get(), decimals)} {unit}".strip())
        btn.setStyleSheet(_VALUE_STYLE)
        btn.setMinimumSize(140, 36)

        def ask():
            value = ask_text(self, title, f"{title} ({_fmt(low)} to {_fmt(high)} {unit}):".replace(" )", ")"),
                             _fmt(get(), decimals), "OK", lambda t: _parse_number(t, low, high, integer))
            if value is None:
                return
            put(value)
            btn.setText(f"{_fmt(get(), decimals)} {unit}".strip())
            self._changed(rebuild)

        btn.clicked.connect(ask)
        return btn

    def _combo(self, options, current, put, rebuild=True, enabled=None):
        """`options`: [(value, title)]; `enabled`: values that can be picked."""
        combo = QComboBox()
        combo.setStyleSheet(COMBO_STYLE)
        combo.setMinimumHeight(36)
        for value, title in options:
            combo.addItem(title, value)
            if enabled is not None and value not in enabled:
                item = combo.model().item(combo.count() - 1)
                item.setEnabled(False)
        index = combo.findData(current)
        combo.setCurrentIndex(max(0, index))

        def picked(i):
            put(combo.itemData(i))
            self._changed(rebuild)

        combo.currentIndexChanged.connect(picked)
        return combo

    def _check(self, text, value, put, rebuild=False):
        box = QCheckBox(text)
        box.setStyleSheet(CHECKBOX_STYLE)
        box.setMinimumHeight(34)
        box.setChecked(bool(value))

        def toggled(on):
            put(bool(on))
            self._changed(rebuild)

        box.toggled.connect(toggled)
        return box

    def _pin_combo(self, pins, current, put):
        """A pin from the connection's list, none, or another typed in."""
        options = [("", "(none)")] + [(p, p) for p in pins]
        if current and current not in pins:
            options.append((current, current))
        options.append((_OTHER, "Other pin…"))
        combo = QComboBox()
        combo.setStyleSheet(COMBO_STYLE)
        combo.setMinimumHeight(36)
        combo.setMinimumWidth(220)
        for value, title in options:
            combo.addItem(title, value)
        combo.setCurrentIndex(max(0, combo.findData(current)))

        def picked(i):
            value = combo.itemData(i)
            if value == _OTHER:
                typed = ask_text(self, "HAL pin", "The HAL pin's full name:", current, "OK", _parse_pin)
                if typed is None:
                    combo.blockSignals(True)
                    combo.setCurrentIndex(max(0, combo.findData(current)))
                    combo.blockSignals(False)
                    return
                value = typed
            put(value)
            self._changed(rebuild=True)

        combo.currentIndexChanged.connect(picked)
        return combo

    def _input_row(self, grid, label, inp):
        """An input: its pin and whether it is active low (a normally
        closed switch reads off when pressed)."""
        sim = self.data["connection"]["kind"] == "sim"
        if sim:
            note = QLabel("simulated")
            note.setStyleSheet(_HINT)
            self._row(grid, label, note)
            return
        combo = self._pin_combo(prof.inputs(self.data), inp["pin"], lambda v: inp.update(pin=v))
        invert = self._check("NC (inverted)", inp["invert"], lambda v: inp.update(invert=v))
        invert.setEnabled(bool(inp["pin"]))
        self._row(grid, label, combo, invert)

    def _output_row(self, grid, label, owner, key, analog=False):
        if self.data["connection"]["kind"] == "sim":
            note = QLabel("simulated")
            note.setStyleSheet(_HINT)
            self._row(grid, label, note)
            return
        pins = prof.analog_outputs(self.data) if analog else prof.outputs(self.data)
        self._row(grid, label, self._pin_combo(pins, owner[key], lambda v: owner.__setitem__(key, v)))

    # -- steps ------------------------------------------------------------------------------

    def _page_machine(self):
        d = self.data
        self._hint("Describe the machine once: the controller writes its LinuxCNC configuration from it "
                   "(ini and HAL files), and the 3D view on the left shows it as you go.")
        grid = self._grid()
        name = QPushButton(d["name"])
        name.setStyleSheet(_VALUE_STYLE)
        name.setMinimumSize(220, 36)

        def ask_name():
            value = ask_text(self, "Name", "The machine's name:", d["name"], "OK", self._check_name)
            if value is not None:
                d["name"] = value
                name.setText(value)
                self._changed()

        name.clicked.connect(ask_name)
        self._row(grid, "Name", name)
        self._row(grid, "Units", self._combo([("mm", "Millimetres"), ("inch", "Inches")], d["units"],
                                             lambda v: d.update(units=v), rebuild=False))
        self._heading("Machine type")
        types = QGridLayout()
        types.setSpacing(8)
        for n, (key, spec) in enumerate(prof.TYPES.items()):
            btn = QPushButton(f"{spec['title']}\n{spec['help']}")
            btn.setCheckable(True)
            btn.setChecked(key == d["type"])
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { text-align: left; padding: 8px 10px; }")
            btn.setMinimumHeight(64)
            btn.clicked.connect(lambda _c=False, k=key: self._set_type(k))
            types.addWidget(btn, n, 0)
        self._page.addLayout(types)
        spec = prof.TYPES[d["type"]]
        if spec["gantry"] or d["type"] == "router_fixed_gantry":
            letter = spec["gantry"] or "Y"
            axis = prof.axis(d, letter)
            if axis is not None:
                self._page.addWidget(self._check(f"Two motors on {letter} (one each side of the gantry)",
                                                 len(axis["motors"]) == 2,
                                                 lambda on, a=axis: self._set_gantry(a, on), rebuild=True))
        self._heading("Start from")
        row = QHBoxLayout()
        buttons = [("Read an existing ini…", self._import)]
        if _EXAMPLE_INI.is_file():      # not in the public copy
            buttons.append(("The R1325 (example)", self._example))
        for text, slot in buttons:
            btn = QPushButton(text)
            btn.setStyleSheet(BUTTON_STYLE)
            btn.setMinimumHeight(38)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        row.addStretch(1)
        self._page.addLayout(row)
        self._hint("Reading an ini takes its axes, travel, homing, drives, switches, spindle, probe and "
                   "E-stop from it and its HAL files. Nothing is written to it.")
        for note in self.notes:
            self._hint(f"• {note}", f"color: {STATUS_MID}; font-size: 12px; background: transparent;")

    @staticmethod
    def _check_name(text):
        text = text.strip()
        if not text or len(text) > prof.MAX_NAME or not prof._NAME.match(text):   # noqa: SLF001
            raise ValueError(f"Plain text, up to {prof.MAX_NAME} characters.")
        return text

    def _set_type(self, key):
        d = self.data
        if key == d["type"]:
            return
        fresh = prof.defaults(key, d["name"])
        d.update(type=key, axes=fresh["axes"])
        if key == "plasma" and d["spindle"]["kind"] != "none":
            d["spindle"]["kind"] = "onoff"          # the torch on output
        self._renumber_outputs()
        self._changed(rebuild=True)

    def _set_gantry(self, axis, on):
        if on and len(axis["motors"]) == 1:
            twin = copy.deepcopy(axis["motors"][0])
            twin["home_input"] = {"pin": "", "invert": twin["home_input"]["invert"]}
            axis["motors"].append(twin)
            axis["home"]["sequence"] = -abs(axis["home"]["sequence"] or 1)
        elif not on and len(axis["motors"]) == 2:
            axis["motors"].pop()
            axis["home"]["sequence"] = abs(axis["home"]["sequence"])
        self._renumber_outputs()

    def _renumber_outputs(self):
        """Motors on outputs 0, 1, 2... in joint order (EtherCAT: the bus
        positions of the drives)."""
        n = 0
        for axis in self.data["axes"]:
            for motor in axis["motors"]:
                motor["output"] = n
                n += 1
        if self.data["connection"]["kind"] == "ethercat":
            self._sync_drives()

    def _import(self):
        from .file_browser_dialog import FileBrowserDialog  # noqa: PLC0415

        dialog = FileBrowserDialog(self, nc_root=store.app_dir().parent, title="Read an ini", extensions=(".ini",),
                                   confirm="Read", copy_from_usb=False, root_label="Configurations",
                                   new_files=False)
        if dialog.exec() != QDialog.Accepted or not dialog.chosen_path:
            return
        self._load_ini(dialog.chosen_path)

    def _example(self):
        self._load_ini(_EXAMPLE_INI)

    def _load_ini(self, path):
        try:
            result = ini_import.import_ini(path)
        except ini_import.ImportError_ as exc:
            show_error(self, "Read an ini", str(exc))
            return
        self.data = result.profile
        self.notes = result.notes
        self._changed(rebuild=True)
        show_info(self, "Read an ini", f"{self.data['name']} read: check each step, then Write. "
                                       "The ini you read is not changed; the wizard writes a new configuration.")

    def _page_connection(self):
        d, conn = self.data, self.data["connection"]
        self._hint("How the controller talks to the drives and the inputs / outputs.")
        grid = self._grid()
        options = [(k, prof.CONNECTION_TITLES[k] + ("" if k in generate.SUPPORTED else " (coming)"))
                   for k in prof.CONNECTIONS]
        self._row(grid, "Connection", self._combo(options, conn["kind"], self._set_connection,
                                                  enabled=generate.SUPPORTED))
        if conn["kind"] == "sim":
            self._hint("Simulation: no machine. LinuxCNC simulates the drives and the home switches, to "
                       "learn the controller and try programs. Pick the real connection when the machine "
                       "is wired.")
            return
        self._hint("EtherCAT: the drives (CiA402, position mode) and Beckhoff terminals on one cable, in bus "
                   "order. Read the bus to fill the lists, or set them by hand.")
        self._row(grid, "Bus cycle", self._number("Bus cycle", lambda: conn["cycle_ns"] / 1e6,
                                                  lambda v: conn.update(cycle_ns=int(round(v * 1e6))),
                                                  "ms", 0.25, 10, 3))
        scan = QPushButton("Read the bus")
        scan.setStyleSheet(BUTTON_STYLE)
        scan.setMinimumHeight(38)
        scan.clicked.connect(self._scan_bus)
        self._row(grid, "What is on the bus", scan)
        self._heading("Drives")
        model = self._drive_model()
        dgrid = self._grid()
        self._row(dgrid, "Drive model", self._combo(
            [(k, v["title"]) for k, v in prof.DRIVES.items()] + [("other", "Other CiA402 drive")], model,
            self._set_drive_model))
        if model == "other":
            first = conn["drives"][0] if conn["drives"] else {"vid": "0x0", "pid": "0x0"}
            for key, title in (("vid", "Vendor id"), ("pid", "Product code")):
                btn = QPushButton(first[key])
                btn.setStyleSheet(_VALUE_STYLE)
                btn.setMinimumSize(140, 36)
                btn.clicked.connect(lambda _c=False, k=key, t=title: self._ask_id(k, t))
                self._row(dgrid, title, btn)
        for joint, axis, k in prof.joints(d):
            motor = axis["motors"][k]
            self._row(dgrid, f"{prof.joint_name(axis, k)} motor's drive: bus position",
                      self._number("Bus position", lambda m=motor: m["output"],
                                   lambda v, m=motor: (m.update(output=int(v)), self._sync_drives()),
                                   "", 0, 63, 0, integer=True))
        self._heading("Terminals")
        tgrid = self._grid()
        for n, term in enumerate(conn["terminals"]):
            remove = QPushButton("✕")
            remove.setStyleSheet(BUTTON_STYLE)
            remove.setFixedSize(36, 36)
            remove.clicked.connect(lambda _c=False, i=n: self._remove_terminal(i))
            self._row(tgrid, f"Terminal {n + 1}",
                      self._number("Bus position", lambda t=term: t["slave"],
                                   lambda v, t=term: t.update(slave=int(v)), "", 0, 63, 0, integer=True),
                      self._combo([(t, t) for t in TERMINAL_TYPES] if term["type"] in TERMINAL_TYPES
                                  else [(term["type"], term["type"])] + [(t, t) for t in TERMINAL_TYPES],
                                  term["type"], lambda v, t=term: t.update(type=v)),
                      remove)
        add = QPushButton("Add a terminal")
        add.setStyleSheet(BUTTON_STYLE)
        add.setMinimumHeight(38)
        add.clicked.connect(self._add_terminal)
        self._page.addWidget(add, alignment=Qt.AlignLeft)

    def _set_connection(self, kind):
        conn = self.data["connection"]
        conn["kind"] = kind
        if kind == "ethercat":
            self._sync_drives()
            if not conn["terminals"]:
                # A coupler, 8 inputs, 8 outputs, 2 analog outputs after the drives.
                first = len(conn["drives"])
                conn["terminals"] = [{"slave": first + i, "type": t}
                                     for i, t in enumerate(("EK1100", "EL1008", "EL2008", "EL4002"))]

    def _drive_model(self):
        drives = self.data["connection"]["drives"]
        for key, spec in prof.DRIVES.items():
            if not drives or all((d["vid"], d["pid"]) == (spec["vid"], spec["pid"]) for d in drives):
                return key
        return "other"

    def _set_drive_model(self, key):
        spec = prof.DRIVES.get(key)
        for drive in self.data["connection"]["drives"]:
            if spec:
                drive.update(vid=spec["vid"], pid=spec["pid"], name="")
            elif (drive["vid"], drive["pid"]) in {(s["vid"], s["pid"]) for s in prof.DRIVES.values()}:
                drive.update(vid="0x00000000", pid="0x00000000")

    def _ask_id(self, key, title):
        def parse(text):
            text = text.strip().lower()
            if not prof._HEX.match(text):          # noqa: SLF001
                raise ValueError("A hex number such as 0x00004321.")
            return "0x" + text[2:].zfill(8)

        value = ask_text(self, title, f"{title} (from the drive's ESI file or `ethercat slaves -v`):",
                         self.data["connection"]["drives"][0][key] if self.data["connection"]["drives"] else "0x",
                         "OK", parse)
        if value is not None:
            for drive in self.data["connection"]["drives"]:
                drive[key] = value
            self._changed(rebuild=True)

    def _sync_drives(self):
        """One drive per motor, at the motor's bus position, of the model
        the drives already are."""
        conn = self.data["connection"]
        old = {d["slave"]: d for d in conn["drives"]}
        template = conn["drives"][0] if conn["drives"] else dict(prof.DRIVES["leadshine_el7"], name="")
        drives = []
        for _joint, axis, k in prof.joints(self.data):
            slave = axis["motors"][k]["output"]
            if slave not in {d["slave"] for d in drives}:
                base = old.get(slave, template)
                drives.append({"slave": slave, "vid": base["vid"], "pid": base["pid"], "name": base.get("name", "")})
        conn["drives"] = sorted(drives, key=lambda d: d["slave"])

    def _scan_bus(self):
        try:
            drives, terminals = bus_scan.scan()
        except bus_scan.ScanError as exc:
            show_error(self, "Read the bus", str(exc))
            return
        conn = self.data["connection"]
        conn["drives"], conn["terminals"] = drives, terminals
        joints = prof.joints(self.data)
        for (_joint, axis, k), drive in zip(joints, drives):
            axis["motors"][k]["output"] = drive["slave"]
        show_info(self, "Read the bus", f"{len(drives)} drive(s) and {len(terminals)} terminal(s) found. "
                                        "The drives are given to the motors in joint order: check them.")
        self._changed(rebuild=True)

    def _add_terminal(self):
        conn = self.data["connection"]
        used = {d["slave"] for d in conn["drives"]} | {t["slave"] for t in conn["terminals"]}
        slave = next(n for n in range(64) if n not in used)
        conn["terminals"].append({"slave": slave, "type": "EL1008"})
        self._changed(rebuild=True)

    def _remove_terminal(self, index):
        del self.data["connection"]["terminals"][index]
        self._changed(rebuild=True)

    def _page_travel(self):
        units = self.data["units"]
        self._hint(f"How far each axis moves, in machine coordinates ({units}), and how fast. The soft "
                   "limits are the travel: LinuxCNC never moves past them once homed.")
        for axis in self.data["axes"]:
            self._heading(f"Axis {axis['letter']}")
            grid = self._grid()
            rotary = axis["letter"] in prof.ROTARY_LETTERS
            u = "°" if rotary else units
            self._row(grid, "Lowest position", self._number("Lowest position", lambda a=axis: a["min"],
                                                            lambda v, a=axis: a.update(min=v), u, -1e5, 1e5))
            self._row(grid, "Highest position", self._number("Highest position", lambda a=axis: a["max"],
                                                             lambda v, a=axis: a.update(max=v), u, -1e5, 1e5))
            self._row(grid, "Max speed", self._number(
                "Max speed", lambda a=axis: a["max_velocity"] * 60,
                lambda v, a=axis: a.update(max_velocity=v / 60), f"{u}/min", 0.1, 1e6, 1))
            self._row(grid, "Acceleration", self._number(
                "Acceleration", lambda a=axis: a["max_acceleration"],
                lambda v, a=axis: a.update(max_acceleration=v), f"{u}/s²", 0.1, 1e6, 1))
            if axis["max"] <= axis["min"]:
                self._hint("The highest position must be above the lowest.", f"color: {STATUS_HIGH};")

    def _page_motors(self):
        self._hint("What moves each axis: the drive's counts for one motor turn (a stepper: full steps × "
                   "microsteps; a servo: its encoder counts, or the drive's electronic gear), the pulleys, "
                   "and how far one turn of the screw or pinion moves the axis.")
        for axis in self.data["axes"]:
            gantry = len(axis["motors"]) > 1
            self._heading(f"Axis {axis['letter']}" + (" (both motors)" if gantry else ""))
            first = axis["motors"][0]
            grid = self._grid()

            def put_all(key, value, a=axis):
                for m in a["motors"]:
                    m[key] = value

            self._row(grid, "Counts per motor turn", self._number(
                "Counts per motor turn", lambda m=first: m["counts_per_rev"],
                lambda v, f=put_all: f("counts_per_rev", v), "", 1, 1e9, 0),
                self._small("Stepper…", lambda f=put_all: self._ask_stepper(f)))
            self._row(grid, "Motor pulley teeth", self._number(
                "Motor pulley teeth", lambda m=first: m["motor_teeth"],
                lambda v, f=put_all: f("motor_teeth", v), "", 1, 1000, 0))
            self._row(grid, "Screw / pinion pulley teeth", self._number(
                "Screw pulley teeth", lambda m=first: m["screw_teeth"],
                lambda v, f=put_all: f("screw_teeth", v), "", 1, 1000, 0))
            unit = "°" if axis["letter"] in prof.ROTARY_LETTERS else self.data["units"]
            self._row(grid, "Moves per screw turn (pitch)", self._number(
                "Pitch", lambda m=first: m["pitch"], lambda v, f=put_all: f("pitch", v), unit, 1e-4, 1e5, 4),
                self._small("Rack…", lambda f=put_all: self._ask_rack(f)))
            for k, motor in enumerate(axis["motors"]):
                self._row(grid, f"{prof.joint_name(axis, k)} turns the other way",
                          self._check("Reverse", motor["reverse"], lambda v, m=motor: m.update(reverse=v)))
            try:
                scale = prof.scale(first)
                rpm = scales.motor_rpm(axis["max_velocity"] * 60, first["motor_teeth"], first["screw_teeth"],
                                       first["pitch"])
                text = f"= {_fmt(abs(scale), 4)} counts per {unit}; the motor turns {rpm:.0f} rpm at max speed."
                if rpm > 3000:
                    text += " That is fast for most motors: check the max speed or the gearing."
                self._hint(text, f"color: {STATUS_MID if rpm > 3000 else TEXT_MUTED}; font-size: 12px;")
            except ValueError:
                pass

    def _small(self, text, slot):
        btn = QPushButton(text)
        btn.setStyleSheet(BUTTON_STYLE)
        btn.setMinimumSize(90, 36)
        btn.clicked.connect(slot)
        return btn

    def _ask_stepper(self, put_all):
        steps = ask_text(self, "Stepper", "Full steps per turn (200 for a 1.8° motor):", "200", "OK",
                         lambda t: _parse_number(t, 1, 10000, True))
        if steps is None:
            return
        micro = ask_text(self, "Stepper", "Microsteps set on the driver:", "8", "OK",
                         lambda t: _parse_number(t, 1, 1024, True))
        if micro is None:
            return
        put_all("counts_per_rev", float(scales.stepper_counts_per_rev(steps, micro)))
        self._changed(rebuild=True)

    def _ask_rack(self, put_all):
        teeth = ask_text(self, "Rack and pinion", "Pinion teeth:", "20", "OK",
                         lambda t: _parse_number(t, 1, 1000, True))
        if teeth is None:
            return
        module = ask_text(self, "Rack and pinion", "Rack module (1, 1.25, 1.5...):", "1", "OK",
                          lambda t: _parse_number(t, 0.1, 20))
        if module is None:
            return
        put_all("pitch", round(scales.rack_pitch(teeth, module), 6))
        self._changed(rebuild=True)

    def _page_switches(self):
        self._hint("The switch each motor homes on. A home switch can be the limit at that end too "
                   "(home + limit); a separate limit (overtravel) switch can guard the other end.")
        kinds = [("none", "No switch"), ("home", "Home switch"), ("home_limit", "Home + limit")]
        for joint, axis, k in prof.joints(self.data):
            motor = axis["motors"][k]
            self._heading(f"{prof.joint_name(axis, k)} motor")
            grid = self._grid()
            self._row(grid, "Switch", self._combo(kinds, motor["limit"], lambda v, m=motor: m.update(limit=v)))
            if motor["limit"] != "none":
                self._input_row(grid, "Home switch input", motor["home_input"])
            self._input_row(grid, "Limit switch input", motor["limit_input"])
            if motor["limit_input"]["pin"]:
                self._row(grid, "Limit switch at", self._combo(
                    [("min", "The low end"), ("max", "The high end"), ("both", "Both ends (in series)")],
                    motor["limit_side"], lambda v, m=motor: m.update(limit_side=v), rebuild=False))
        if self.data["connection"]["kind"] != "sim":
            self._hint("NC (normally closed) switches read off when pressed: tick NC for them. They are the "
                       "safer kind, a cut wire reads as pressed.")

    def _page_homing(self):
        self._hint("Homing finds each axis' switch, then moves to the position after homing. Axes home in "
                   "their order (lowest first; Z usually first, to lift the tool). The 3D view plays it.")
        for axis in self.data["axes"]:
            home = axis["home"]
            gantry = len(axis["motors"]) > 1
            self._heading(f"Axis {axis['letter']}")
            grid = self._grid()
            toward = "max" if home["search_velocity"] > 0 else "min"
            self._row(grid, "Search toward", self._combo(
                [("min", "The low end (−)"), ("max", "The high end (+)")], toward,
                lambda v, h=home: self._set_direction(h, v), rebuild=False))
            unit = self.data["units"]
            self._row(grid, "Search speed", self._number(
                "Search speed", lambda h=home: abs(h["search_velocity"]) * 60,
                lambda v, h=home: h.update(search_velocity=self._signed(h, v / 60)), f"{unit}/min", 0, 1e5, 1))
            self._row(grid, "Latch speed (slow, off the switch)", self._number(
                "Latch speed", lambda h=home: abs(h["latch_velocity"]) * 60,
                lambda v, h=home: h.update(latch_velocity=self._signed(h, v / 60)), f"{unit}/min", 0.1, 1e5, 1))
            self._row(grid, "Switch position", self._number(
                "Switch position", lambda h=home: h["switch_position"],
                lambda v, h=home: h.update(switch_position=v), unit, -1e5, 1e5))
            self._row(grid, "Position after homing", self._number(
                "Position after homing", lambda h=home: h["final_position"],
                lambda v, h=home: h.update(final_position=v), unit, axis["min"], axis["max"]))
            self._row(grid, "Order", self._number(
                "Homing order", lambda h=home: abs(h["sequence"]),
                lambda v, h=home, g=gantry: h.update(sequence=-int(v) if g and h["sequence"] < 0 else int(v)),
                "", 0, 9, 0, integer=True))
            if gantry:
                self._row(grid, "", self._check("Square the gantry (each motor on its own switch)",
                                                home["sequence"] < 0,
                                                lambda on, h=home: h.update(sequence=-max(1, abs(h["sequence"]))
                                                                            if on else abs(h["sequence"]))))

    @staticmethod
    def _signed(home, value):
        return value if home["search_velocity"] >= 0 else -value

    def _set_direction(self, home, toward):
        sign = 1 if toward == "max" else -1
        home["search_velocity"] = sign * abs(home["search_velocity"] or 10.0)
        home["latch_velocity"] = sign * abs(home["latch_velocity"] or 2.0)

    def _page_spindle(self):
        sp = self.data["spindle"]
        torch = self.data["type"] == "plasma"
        self._hint("The torch's on output." if torch else "How the spindle is started and its speed set.")
        grid = self._grid()
        kinds = [("none", "None"), ("onoff", "On / off"), ("analog", "0-10 V speed (VFD)"),
                 ("pwm", "PWM speed")]
        self._row(grid, "Spindle", self._combo(kinds, sp["kind"], lambda v: sp.update(kind=v)))
        if sp["kind"] == "none":
            return
        self._output_row(grid, "On output", sp, "on_output")
        if sp["kind"] in ("analog", "pwm"):
            self._output_row(grid, "Speed output", sp, "speed_output", analog=True)
            self._row(grid, "Max speed", self._number("Max speed", lambda: sp["max_rpm"],
                                                      lambda v: sp.update(max_rpm=v), "rpm", 1, 200000, 0))
            self._row(grid, "Min speed", self._number("Min speed", lambda: sp["min_rpm"],
                                                      lambda v: sp.update(min_rpm=v), "rpm", 0, 200000, 0))
            self._row(grid, "Volts at max speed", self._number("Volts at max speed", lambda: sp["max_volts"],
                                                               lambda v: sp.update(max_volts=v), "V", 0.1, 24, 2))
            self._hint("Set the VFD to take its speed from the 0-10 V input and its run from the on output. "
                       "Modbus VFDs come later.")

    def _page_probe(self):
        pr = self.data["probe"]
        self._hint("The 3D touch probe and the tool length sensor (TLS). Either one stops a probing move.")
        grid = self._grid()
        self._input_row(grid, "3D probe input", pr["probe_input"])
        self._input_row(grid, "Tool setter (TLS) input", pr["tls_input"])

    def _page_safety(self):
        s, c = self.data["safety"], self.data["coolant"]
        self._hint("The E-stop stays hard-wired: it cuts the drives' power itself. The controller only reads "
                   "it, to stop the program and turn the machine off. A real machine is not written without "
                   "its E-stop input.", f"color: {TEXT_COLOR}; background: transparent;")
        grid = self._grid()
        self._input_row(grid, "E-stop chain input (on = OK)", s["estop_input"])
        if self.data["connection"]["kind"] == "ethercat":
            self._row(grid, "", self._check("Stop when the bus is not all in operation", s["bus_check"],
                                            lambda v: s.update(bus_check=v)))
        if prof.axis(self.data, "Z") is not None:
            self._output_row(grid, "Z brake output (released while Z is held)", s, "z_brake_output")
        self._heading("Coolant")
        cgrid = self._grid()
        self._output_row(cgrid, "Mist output (M7)", c, "mist_output")
        self._output_row(cgrid, "Flood output (M8)", c, "flood_output")

    def _page_review(self):
        try:
            clean = prof.clean(self.data)
        except prof.ProfileError as exc:
            self._hint(f"⚠ {exc}", f"color: {STATUS_HIGH}; background: transparent;")
            return
        problems = prof.problems(clean)
        if not any(level == "error" for level, _t in problems):
            self._hint("Ready to write. Nothing moves: the configuration is only written to files.",
                       f"color: {ACCENT}; background: transparent;")
        for level, text in problems:
            colour = STATUS_HIGH if level == "error" else STATUS_MID
            self._hint(("⛔ " if level == "error" else "⚠ ") + text,
                       f"color: {colour}; font-size: 12px; background: transparent;")
        for text in generate.system_notes(clean):
            self._hint("⚠ " + text, f"color: {STATUS_MID}; font-size: 12px; background: transparent;")
        self._heading("The machine")
        grid = self._grid()
        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)
        conn = clean["connection"]
        self._row(grid, "Type", self._label(prof.TYPES[clean["type"]]["title"]))
        self._row(grid, "Connection", self._label(prof.CONNECTION_TITLES[conn["kind"]]))
        self._row(grid, "Kinematics", self._label(prof.kinematics(clean)))
        for _joint, axis, k in prof.joints(clean):
            m = axis["motors"][k]
            self._row(grid, f"{prof.joint_name(axis, k)}", self._label(
                f"{_fmt(axis['min'])} to {_fmt(axis['max'])} {clean['units']}, "
                f"{_fmt(abs(prof.scale(m)), 4)} counts/{clean['units']}"
                + (f", output {m['output']}" if conn["kind"] != "sim" else "")))
        folder = store.machine_folder(clean)
        self._heading("Files")
        self._hint(f"Written to {folder}. Files there already are kept as .bak. Your other configurations "
                   "are not touched.")
        row = QHBoxLayout()
        for text, which in (("Show the ini", ".ini"), ("Show the HAL", ".hal"), ("Show the XML", ".xml")):
            if which != ".ini" and conn["kind"] == "sim":
                continue
            btn = QPushButton(text)
            btn.setStyleSheet(BUTTON_STYLE)
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _c=False, w=which: self._show_file(w))
            row.addWidget(btn)
        row.addStretch(1)
        self._page.addLayout(row)

    def _label(self, text):
        label = QLabel(text)
        label.setStyleSheet(_TEXT)
        label.setWordWrap(True)
        return label

    def _show_file(self, suffix):
        try:
            texts = generate.files(self.data, store.app_dir())
        except (generate.GenerateError, prof.ProfileError) as exc:
            show_error(self, "Machine setup", str(exc))
            return
        name = next((n for n in texts if n.endswith(suffix)), None)
        if name is not None:
            TextDialog(self, name, texts[name]).exec()

    def _write(self):
        try:
            clean = prof.clean(self.data)
            generate.files(clean, store.app_dir())
        except (generate.GenerateError, prof.ProfileError) as exc:
            show_error(self, "Machine setup", f"Not written: {exc}")
            return
        there = store.existing(clean)
        if there is not None and not ask_confirm(
                self, "Machine setup", f"{there.name} is there already. Write over it? (The old files are "
                                       "kept as .bak.)", "Write", "Cancel"):
            return
        try:
            self.written = store.write(clean)
        except (OSError, generate.GenerateError) as exc:
            show_error(self, "Machine setup", f"Not written: {exc}")
            return
        choices = {"At the next start": "next"}
        if self._can_start_now:
            choices["Start it now"] = "now"
        answer = ask_choice(self, "Machine setup", f"{clean['name']} written:\n{self.written}\n\n"
                                                   "Start the controller with it?", list(choices),
                            list(choices)[-1], cancel="Not now")
        self.start = choices.get(answer, "")
        self.preview.shutdown()
        self.accept()


class TextDialog(FramelessDialog):
    """A generated file, read only."""

    def __init__(self, parent, title, text):
        super().__init__(parent, title)
        self.panel_layout.addWidget(title_label(title))
        view = QPlainTextEdit(text)
        view.setReadOnly(True)
        view.setLineWrapMode(QPlainTextEdit.NoWrap)
        view.setStyleSheet(f"color: {TEXT_COLOR}; font-family: monospace; font-size: 12px;")
        view.setMinimumSize(900, 560)
        self.panel_layout.addWidget(view)
        close = dialog_button("Close", "accept")
        close.clicked.connect(self.accept)
        self.panel_layout.addWidget(close, alignment=Qt.AlignRight)

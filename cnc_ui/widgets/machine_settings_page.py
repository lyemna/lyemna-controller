# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings › Setup: the machine configuration the controller runs, read
from its ini (and HAL, EtherCAT XML), which stays the reference; Edit in
the wizard, a new machine, another configuration or the simulator.

The flow shared with the first start's welcome is here too (run the
wizard, open an ini, choose what starts next), driven by the main
window through `bind`."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..machine_setup import ini_import, store
from ..machine_setup import profile as prof
from ..theme import BUTTON_STYLE, STATUS_MID, TEXT_COLOR, TEXT_MUTED, WIDE_BUTTON_PADDING
from .message_dialog import ask_choice, show_error

_SECTION = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;"
_SIM_INI = "lyemna_sim.ini"


def _fmt(value):
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text or "0"


class MachineSetupFlow:
    """The wizard, Open and the start choice, for the welcome and the page.
    `start_now(ini)` (the main window) restarts with `ini`, or returns
    False when it can't (then it starts at the next start)."""

    def __init__(self, parent, ini_path, can_start_now, start_now):
        self._parent = parent
        self.ini_path = Path(ini_path) if ini_path else None
        self._can_start_now = can_start_now
        self._start_now = start_now

    def wizard(self, profile=None, notes=()):
        from .setup_wizard import SetupWizard  # noqa: PLC0415 - VTK, built on demand

        dialog = SetupWizard(self._parent, profile, notes, can_start_now=self._can_start_now())
        if dialog.exec() != QDialog.Accepted or dialog.written is None:
            return False
        self._apply(dialog.written, dialog.start)
        return True

    def edit_current(self):
        profile, notes = None, ()
        if self.ini_path is not None:
            try:
                result = ini_import.import_ini(self.ini_path)
                profile, notes = result.profile, result.notes
            except ini_import.ImportError_ as exc:
                show_error(self._parent, "Setup", f"{exc}\nThe wizard starts from a new machine.")
        return self.wizard(profile, notes)

    def open_ini(self):
        from .file_browser_dialog import FileBrowserDialog  # noqa: PLC0415

        dialog = FileBrowserDialog(self._parent, nc_root=store.app_dir().parent, title="Open a configuration",
                                   extensions=(".ini",), confirm="Open", copy_from_usb=False,
                                   root_label="Configurations", new_files=False)
        if dialog.exec() != QDialog.Accepted or not dialog.chosen_path:
            return False
        path = Path(dialog.chosen_path)
        try:
            result = ini_import.import_ini(path)
        except ini_import.ImportError_ as exc:
            show_error(self._parent, "Open a configuration", str(exc))
            return False
        p = result.profile
        text = (f"{p['name']}: {prof.TYPES[p['type']]['title']}, {prof.coordinates(p)}, "
                f"{prof.CONNECTION_TITLES[p['connection']['kind']]}.\n\nStart the controller with it?")
        return self._ask_start(path, text)

    def use_simulator(self):
        return self._ask_start(store.app_dir() / _SIM_INI, "Start the controller with the simulator?")

    def _ask_start(self, ini, text):
        choices = {"At the next start": "next"}
        if self._can_start_now():
            choices["Start it now"] = "now"
        answer = ask_choice(self._parent, "Setup", text, list(choices), list(choices)[-1], cancel="Cancel")
        if answer is None:
            return False
        self._apply(ini, choices[answer])
        return True

    def _apply(self, ini, start):
        if not start:
            return
        store.set_start_ini(ini)
        if start == "now":
            self._start_now(Path(ini))


class MachineSettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.flow = None
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)
        title = QLabel("Setup")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(title)
        hint = QLabel("The machine this controller runs, as its configuration (ini) says. Edit opens it in "
                      "the setup wizard, which writes a new configuration in machines/; the files you read "
                      "are never changed.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        root.addWidget(hint)
        row = QHBoxLayout()
        self.buttons = {}
        for key, text in (("edit", "Edit in the wizard"), ("new", "New machine"), ("open", "Open a configuration"),
                          ("sim", "Use the simulator")):
            btn = QPushButton(text)
            btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _c=False, k=key: self._on_button(k))
            row.addWidget(btn)
            self.buttons[key] = btn
        row.addStretch(1)
        root.addLayout(row)
        self._body = QVBoxLayout()
        self._body.setSpacing(4)
        root.addLayout(self._body)
        root.addStretch(1)
        self._shown_for = None

    def bind(self, flow):
        self.flow = flow
        self._shown_for = None

    def showEvent(self, event):
        super().showEvent(event)
        if self.flow is not None and self._shown_for != self.flow.ini_path:
            self.refresh()

    def _on_button(self, key):
        if self.flow is None:
            return
        done = {"edit": self.flow.edit_current, "new": self.flow.wizard, "open": self.flow.open_ini,
                "sim": self.flow.use_simulator}[key]()
        if done:
            self.refresh()

    def _clear(self):
        while self._body.count():
            item = self._body.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
            elif item.layout() is not None:
                lay = item.layout()
                while lay.count():
                    sub = lay.takeAt(0)
                    if sub.widget() is not None:
                        sub.widget().deleteLater()

    def _section(self, text):
        label = QLabel(text)
        label.setStyleSheet(_SECTION)
        self._body.addSpacing(6)
        self._body.addWidget(label)

    def _rows(self, rows):
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        for n, (name, value) in enumerate(rows):
            a, b = QLabel(name), QLabel(value)
            a.setStyleSheet(f"color: {TEXT_MUTED};")
            b.setStyleSheet(f"color: {TEXT_COLOR};")
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(a, n, 0)
            grid.addWidget(b, n, 1)
        self._body.addLayout(grid)

    def refresh(self):
        """Read the running configuration again and show it."""
        self._clear()
        flow = self.flow
        if flow is None:
            return
        self._shown_for = flow.ini_path
        start = store.start_ini()
        self._section("CONFIGURATION")
        self._rows([("Running", str(flow.ini_path) if flow.ini_path else "the simulator (no LinuxCNC)"),
                    ("Next start", str(start) if start else "the simulator")])
        if flow.ini_path is None:
            return
        try:
            result = ini_import.import_ini(flow.ini_path)
        except ini_import.ImportError_ as exc:
            self._rows([("Problem", str(exc))])
            return
        p = result.profile
        conn = p["connection"]
        self._section("MACHINE")
        self._rows([("Name", p["name"]), ("Type", prof.TYPES[p["type"]]["title"]),
                    ("Kinematics", prof.kinematics(p)), ("Units", p["units"]),
                    ("Connection", prof.CONNECTION_TITLES[conn["kind"]]
                     + (f", {conn['cycle_ns'] / 1e6:g} ms cycle" if conn["kind"] != "sim" else ""))])
        if conn["kind"] == "ethercat":
            self._rows([("Drives", ", ".join(f"{d['slave']}: {d['vid']}/{d['pid']}" for d in conn["drives"])
                         or "none"),
                        ("Terminals", ", ".join(f"{t['slave']}: {t['type']}" for t in conn["terminals"]) or "none")])
        self._section("AXES")
        rows = []
        for axis in p["axes"]:
            home = axis["home"]
            rows.append((f"Axis {axis['letter']}",
                         f"{_fmt(axis['min'])} to {_fmt(axis['max'])} {p['units']}, "
                         f"{_fmt(axis['max_velocity'] * 60)} {p['units']}/min, "
                         f"{_fmt(axis['max_acceleration'])} {p['units']}/s²; home: switch at "
                         f"{_fmt(home['switch_position'])}, then {_fmt(home['final_position'])}, order "
                         f"{home['sequence']}"))
        for _joint, axis, k in prof.joints(p):
            m = axis["motors"][k]
            switch = m["home_input"]["pin"] or "no home switch"
            if m["home_input"]["invert"]:
                switch += " (NC)"
            if m["limit_input"]["pin"]:
                switch += f"; limit {m['limit_input']['pin']} ({m['limit_side']})"
            rows.append((f"Motor {prof.joint_name(axis, k)}",
                         f"output {m['output']}, {_fmt(abs(prof.scale(m)))} counts/{p['units']}"
                         f"{' reversed' if m['reverse'] else ''}; {switch}"))
        self._rows(rows)
        sp, pr, sf = p["spindle"], p["probe"], p["safety"]
        self._section("SPINDLE, PROBE, SAFETY")
        self._rows([("Spindle", sp["kind"] + (f", {_fmt(sp['max_rpm'])} rpm, on {sp['on_output'] or '-'}, speed "
                                              f"{sp['speed_output'] or '-'}" if sp["kind"] != "none" else "")),
                    ("3D probe", pr["probe_input"]["pin"] or "-"), ("Tool setter", pr["tls_input"]["pin"] or "-"),
                    ("E-stop", (sf["estop_input"]["pin"] or "-") + (", bus state checked" if sf["bus_check"] and
                                                                    conn["kind"] == "ethercat" else "")),
                    ("Z brake", sf["z_brake_output"] or "-")])
        if result.notes:
            self._section("NOT READ")
            for note in result.notes:
                label = QLabel(f"• {note}")
                label.setWordWrap(True)
                label.setStyleSheet(f"color: {STATUS_MID}; font-size: 12px;")
                self._body.addWidget(label)

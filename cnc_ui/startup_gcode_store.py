# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The one copy of the startup G-code (Help page > Startup G-code). It
loads and saves startup_gcode_settings.json next to the ini, and sends the
lines by MDI once per machine-on: when the machine is on, every axis is
homed and the interpreter is idle (LinuxCNC refuses MDI before homing).

Lives with the machine side (main window __init__), so it is kept when the
UI is rebuilt for a new theme. Doesn't import theme.py.
"""

from PySide6.QtCore import QObject, Signal

from . import startup_gcode as sg


class StartupGcodeStore(QObject):
    changed = Signal(object)    # sg.StartupGcode
    problem = Signal(str)       # for the Problems log
    ran = Signal(list)          # the lines just sent (for the Output log)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = sg.StartupGcode()
        self._path = None
        self._bridge = None
        self._machine_on = False
        self._homed = False
        self._idle = True
        # Sent for this machine-on already: once per switch-on, not after
        # every program or re-home.
        self._done = False

    def bind(self, bridge):
        self._bridge = bridge
        self._path = bridge.ini_path.parent / sg.SETTINGS_FILE
        self.settings, problem = sg.load(self._path)
        if problem:
            self.problem.emit(problem)
        bridge.machineOnChanged.connect(self._on_machine_on)
        bridge.homedChanged.connect(self._on_homed)
        bridge.interpIdleChanged.connect(self._on_idle)
        self.changed.emit(self.settings)

    def update(self, enabled, text):
        """Check and save; ValueError (with the reason) keeps the old ones."""
        settings = sg.StartupGcode(bool(enabled), tuple(sg.check_text(text)))
        if self._path is not None:
            try:
                settings = sg.save(self._path, settings)
            except OSError as exc:
                raise ValueError(f"Could not save the startup G-code: {exc}") from exc
        self.settings = settings
        self.changed.emit(settings)
        return settings

    def run_now(self):
        """Send the saved lines now (the page confirms first). False when
        the machine can't take MDI yet."""
        if not self._ready():
            return False
        self._send()
        return True

    def _ready(self):
        return self._bridge is not None and self._machine_on and self._homed and self._idle

    def _on_machine_on(self, on):
        self._machine_on = bool(on)
        if not on:
            self._done = False
        self._maybe_run()

    def _on_homed(self, *axes):
        self._homed = bool(axes) and all(axes)
        self._maybe_run()

    def _on_idle(self, idle):
        self._idle = bool(idle)
        self._maybe_run()

    def _maybe_run(self):
        if self._done or not self._ready():
            return
        self._done = True
        if self.settings.enabled and sg.mdi_lines(self.settings.lines):
            self._send()

    def _send(self):
        lines = sg.mdi_lines(self.settings.lines)
        for line in lines:
            # mdi() reports a refusal itself (mdiRefused); stop there so a
            # later line doesn't run in a mode the refused one should set.
            if self._bridge.mdi(line) is False:
                break
        self.ran.emit(lines)

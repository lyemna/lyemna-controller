# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The one copy of the macros (Program page > Macros). Loads and saves
macros.json next to the ini, keeps the generated subroutine files in step
(macros.py), and runs a macro by MDI (`o<lyemna_macro_<id>> call`).

Lives with the machine side (main window __init__), so it is kept when the
UI is rebuilt for a new theme. Doesn't import theme.py.
"""

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import macros as mc


class MacroStore(QObject):
    changed = Signal(list)      # [macros.Macro], sorted by ID
    problem = Signal(str)       # for the Problems log
    ran = Signal(object)        # the macros.Macro just sent (for the Output log)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.macros = []
        self._path = None
        self._folder = None
        self._bridge = None
        self._machine_on = False
        self._homed = False
        self._idle = True

    def bind(self, bridge):
        self._bridge = bridge
        base = Path(bridge.ini_path).parent
        self._path = base / mc.SETTINGS_FILE
        self._folder = self._subroutine_folder(bridge, base)
        self.macros, problem = mc.load(self._path)
        if problem:
            self.problem.emit(problem)
        self._write_subroutines()
        bridge.machineOnChanged.connect(self._on_machine_on)
        bridge.homedChanged.connect(self._on_homed)
        bridge.interpIdleChanged.connect(self._on_idle)
        self.changed.emit(list(self.macros))

    @staticmethod
    def _subroutine_folder(bridge, base):
        """The first [RS274NGC] SUBROUTINE_PATH entry, inside the config
        folder (anything that leads out of it falls back to subroutines/):
        LinuxCNC finds the macros there."""
        raw = bridge.read_ini_value("RS274NGC", "SUBROUTINE_PATH") or "subroutines"
        first = raw.split(":")[0].strip() or "subroutines"
        folder = (base / first).resolve()
        if base.resolve() not in folder.parents and folder != base.resolve():
            folder = base / "subroutines"
        return folder

    def _write_subroutines(self):
        if self._folder is None:
            return
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            mc.write_subroutines(self._folder, self.macros)
        except OSError as exc:
            self.problem.emit(f"Macros: could not write the subroutine files: {exc}")

    def get(self, macro_id):
        return next((m for m in self.macros if m.id == macro_id), None)

    def next_id(self):
        return mc.next_id(self.macros)

    def save_macro(self, macro, old_id=None):
        """Add or replace a macro (`old_id`: the ID it had, when it was
        renumbered). ValueError (with the reason) leaves everything as it
        was."""
        macro = mc.check_macro(macro)
        others = [m for m in self.macros if m.id not in (macro.id, old_id)]
        if old_id != macro.id and any(m.id == macro.id for m in self.macros):
            raise ValueError(f"{macro.label} is already used by another macro")
        self._commit(sorted([*others, macro], key=lambda m: m.id))
        return macro

    def delete_macro(self, macro_id):
        self._commit([m for m in self.macros if m.id != macro_id])

    def _commit(self, macros):
        if self._path is not None:
            try:
                macros = mc.save(self._path, macros)
            except OSError as exc:
                raise ValueError(f"Could not save the macros: {exc}") from exc
        self.macros = list(macros)
        self._write_subroutines()
        self.changed.emit(list(self.macros))

    # -- running --------------------------------------------------------------

    def run_problem(self, macro_id):
        """Why the macro can't run now, or None."""
        if self.get(macro_id) is None:
            return "This macro isn't saved."
        if self._bridge is None:
            return "No machine connection."
        if not self._machine_on:
            return "Turn the machine on first (Reset)."
        if not self._homed:
            return "Home all axes first."
        if not self._idle:
            return "Wait until the machine is idle (no program or command running)."
        return None

    def run(self, macro_id):
        """Send the macro's call by MDI (the page confirms first). Returns
        None when sent, or the reason it wasn't."""
        problem = self.run_problem(macro_id)
        if problem:
            return problem
        macro = self.get(macro_id)
        if getattr(self._bridge, "is_simulated", False):
            # The in-process simulation has no interpreter to run the
            # subroutine: it gets the macro's lines one by one (plain moves
            # and T / F / S / M words; o-words and parameters do nothing).
            for line in mc.mdi_lines(macro.code):
                if self._bridge.mdi(line) is False:
                    return "Refused - see the Problems tab."
        elif self._bridge.mdi(macro.call_line) is False:
            return "Refused - see the Problems tab."
        self.ran.emit(macro)
        return None

    def _on_machine_on(self, on):
        self._machine_on = bool(on)

    def _on_homed(self, *axes):
        self._homed = bool(axes) and all(axes)

    def _on_idle(self, idle):
        self._idle = bool(idle)

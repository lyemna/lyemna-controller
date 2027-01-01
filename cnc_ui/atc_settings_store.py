# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The one copy of the ATC settings, shared by the ATC page and the
Settings dialog's ATC category. Every change goes through update(), which
validates (against the machine's travel once known), saves
atc_settings.json next to the ini and rewrites lyemna_atc_settings.ngc for
the M6 routine, then tells both views. It also keeps lyemna_atc_pocket.ngc
(each tool's rack pocket, for M6) in step with the tool table.

The spindle sensors (atc.SpindleSensors) are read once from the ini's
[ATC] section and written into the same file. If that section is
malformed, Automatic stays off: the machine was meant to have those
checks, so it must not run the rack without them."""

from dataclasses import replace

from PySide6.QtCore import QObject, Signal

from . import atc


class AtcSettingsStore(QObject):
    changed = Signal(object)  # atc.AtcSettings
    # For the Problems log (bad settings file, M6 settings not written).
    problem = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = atc.AtcSettings()
        self.limits = None
        self._bridge = None
        self._path = None
        self._tool_table = None
        self.sensors = atc.NO_SENSORS
        self._sensor_problem = None

    def set_tool_table(self, table):
        """The tool table whose pockets M6 reads - before bind()."""
        self._tool_table = table
        table.changed.connect(self._write_pockets)

    def bind(self, bridge):
        self._bridge = bridge
        self._path = bridge.ini_path.parent / atc.SETTINGS_FILE
        bridge.axisLimitsChanged.connect(self._set_limits)
        self.settings, problem = atc.load_settings(self._path)
        if problem:
            self.problem.emit(problem)
        self.sensors, self._sensor_problem = atc.parse_sensors(
            lambda key: bridge.read_ini_value(atc.ATC_SECTION, key)
        )
        if self._sensor_problem:
            self.problem.emit(self._sensor_problem)
            if self.settings.auto:
                self.settings = replace(self.settings, auto=False)
                self.problem.emit(f"ATC switched to Manual: {self._sensor_problem}")
        self._write_ngc()
        self.changed.emit(self.settings)

    def _set_limits(self, limits):
        self.limits = dict(limits) or None
        try:
            self.settings.validated(self.limits)
        except ValueError as exc:
            # Saved before the travel was known (or the ini changed):
            # never leave the rack armed with a position out of reach.
            if self.settings.auto:
                self.settings = replace(self.settings, auto=False)
                self._write_ngc()
                self.changed.emit(self.settings)
                self.problem.emit(f"ATC switched to Manual: {exc}")

    def update(self, **changes):
        """Apply and save `changes`; ValueError (with a message for the
        operator) leaves the settings as they were."""
        settings = replace(self.settings, **changes).validated(self.limits)
        if settings.auto and self._sensor_problem:
            raise ValueError(f"Fix the ini first - {self._sensor_problem}")
        if settings == self.settings:
            return settings
        if self._path is not None:
            try:
                atc.save_settings(self._path, settings, self.limits)
            except OSError as exc:
                raise ValueError(f"Could not save the ATC settings: {exc}") from exc
        self.settings = settings
        self._write_ngc()
        self.changed.emit(settings)
        return settings

    def _subroutine_dir(self):
        folder = self._bridge.subroutine_dir() if self._bridge is not None else None
        if folder is None or not folder.is_dir():
            self.problem.emit(
                "ATC: no [RS274NGC] SUBROUTINE_PATH folder - M6 can't read its settings."
            )
            return None
        return folder

    def _write_ngc(self):
        folder = self._subroutine_dir()
        if folder is None:
            return
        try:
            atc.write_settings_ngc(folder, self.settings, sensors=self.sensors)
        except (OSError, ValueError) as exc:
            self.problem.emit(f"ATC settings for M6 not written: {exc}")
        # The rack size decides which table pockets are rack pockets.
        self._write_pockets()

    def _write_pockets(self):
        if self._tool_table is None or self._bridge is None:
            return
        folder = self._subroutine_dir()
        if folder is None:
            return
        try:
            atc.write_pocket_ngc(folder, self._tool_table.tools(), self.settings.pockets)
        except OSError as exc:
            self.problem.emit(f"ATC tool pockets for M6 not written: {exc}")

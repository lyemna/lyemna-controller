# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The one copy of the probe settings, shared by the Probe page and the
Settings dialog's Probe category: every change goes through update(),
which validates, saves probe_settings.json next to the ini and rewrites
the pendant's lyemna_probe_settings.ngc, then tells both views."""

from dataclasses import replace

from PySide6.QtCore import QObject, Signal

from . import probing
from .tool_actions import probe_tool_number


class ProbeSettingsStore(QObject):
    changed = Signal(object)  # probing.ProbeSettings
    # For the Problems log (bad settings file, pendant file not written).
    problem = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = probing.ProbeSettings()
        self._bridge = None
        self._path = None

    def bind(self, bridge):
        self._bridge = bridge
        self._path = bridge.ini_path.parent / probing.SETTINGS_FILE
        self.settings, problem = probing.load_settings(self._path)
        if problem:
            self.problem.emit(problem)
        self._write_pendant_settings()
        self.changed.emit(self.settings)

    def probe_tool(self):
        return probe_tool_number(self._bridge) if self._bridge is not None else None

    def update(self, **changes):
        """Apply and save `changes`; ValueError (with a message for the
        operator) leaves the settings as they were."""
        settings = replace(self.settings, **changes).validated()
        if settings == self.settings:
            return settings
        if self._path is not None:
            try:
                probing.save_settings(self._path, settings)
            except OSError as exc:
                raise ValueError(f"Could not save the probe settings: {exc}") from exc
        self.settings = settings
        self._write_pendant_settings()
        self.changed.emit(settings)
        return settings

    def _write_pendant_settings(self):
        folder = self._bridge.subroutine_dir() if self._bridge is not None else None
        if folder is None or not folder.is_dir():
            return
        try:
            probing.write_pendant_settings(folder, self.settings, self.probe_tool())
        except (OSError, ValueError) as exc:
            self.problem.emit(f"Pendant probe settings not written: {exc}")

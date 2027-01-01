# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The one copy of the tool length sensor settings, shared by the Settings
dialog's TLS category and the TLS button. Every change goes through
update(), which validates (against the machine's travel once known),
saves tls_settings.json next to the ini and rewrites
lyemna_tls_settings.ngc for lyemna_tls.ngc / M6, then tells the views.
A calibration reported by the routine (TLS|op=calibrated) is saved here."""

from dataclasses import replace

from PySide6.QtCore import QObject, Signal

from . import tls


class TlsSettingsStore(QObject):
    changed = Signal(object)  # tls.TlsSettings
    # For the Problems log (bad settings file, routine settings not written).
    problem = Signal(str)
    # For the Output log: what a measurement or calibration found.
    report = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = tls.TlsSettings()
        self.limits = None
        self._bridge = None
        self._path = None

    def bind(self, bridge):
        self._bridge = bridge
        self._path = bridge.ini_path.parent / tls.SETTINGS_FILE
        bridge.axisLimitsChanged.connect(self._set_limits)
        bridge.tlsEvent.connect(self._on_event)
        self.settings, problem = tls.load_settings(self._path)
        if problem:
            self.problem.emit(problem)
        self._write_ngc()
        self.changed.emit(self.settings)

    def _set_limits(self, limits):
        self.limits = dict(limits) or None
        try:
            self.settings.validated(self.limits)
        except ValueError as exc:
            # Saved before the travel was known (or the ini changed): the
            # routine stops on its own at a soft limit, but say why now.
            self.problem.emit(f"TLS settings: {exc}")

    def update(self, **changes):
        """Apply and save `changes`; ValueError (with a message for the
        operator) leaves the settings as they were."""
        settings = replace(self.settings, **changes).validated(self.limits)
        if settings == self.settings:
            return settings
        if self._path is not None:
            try:
                tls.save_settings(self._path, settings, self.limits)
            except OSError as exc:
                raise ValueError(f"Could not save the TLS settings: {exc}") from exc
        self.settings = settings
        self._write_ngc()
        self.changed.emit(settings)
        return settings

    def _on_event(self, event):
        if event.op not in ("measured", "calibrated"):
            return  # start / end: for the 3D view's trace
        tool = event.values["tool"]
        length = event.values["length"]
        if event.op == "measured":
            self.report.emit(f"TLS: T{tool} measured {length:.4f} mm.")
            return
        sensor_z = round(float(event.values["sensor_z"]), 4)
        try:
            # Start Z is checked against the new reference: a calibration
            # that would put the longest tool into the sensor isn't kept.
            self.update(sensor_z=sensor_z, calibrated=True)
        except ValueError as exc:
            self.problem.emit(f"TLS calibration (reference Z {sensor_z:.4f}) not saved: {exc}")
            return
        self.report.emit(
            f"TLS calibrated with T{tool} ({length:.4f} mm): reference Z {sensor_z:.4f}."
        )

    def _write_ngc(self):
        folder = self._bridge.subroutine_dir() if self._bridge is not None else None
        if folder is None or not folder.is_dir():
            self.problem.emit(
                "TLS: no [RS274NGC] SUBROUTINE_PATH folder - the TLS routine can't read its settings."
            )
            return
        try:
            tls.write_settings_ngc(folder, self.settings)
        except (OSError, ValueError) as exc:
            self.problem.emit(f"TLS settings for the routine not written: {exc}")

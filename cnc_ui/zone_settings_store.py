# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The one copy of the zones, shared by the Zones page, its map, the 3D
view and the jog guard. Every change goes through update() or set_zones(),
which validate (against the machine's travel once known), save
zones_settings.json next to the ini, then tell everyone (changed)."""

from dataclasses import replace

from PySide6.QtCore import QObject, Signal

from . import zones


class ZoneSettingsStore(QObject):
    changed = Signal(object)  # zones.ZoneSettings
    # For the Problems log (bad zones file, zones not saved).
    problem = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = zones.ZoneSettings()
        self.limits = None
        self._path = None

    def bind(self, bridge):
        self._path = bridge.ini_path.parent / zones.SETTINGS_FILE
        bridge.axisLimitsChanged.connect(self._set_limits)
        self.settings, problem = zones.load_settings(self._path)
        if problem:
            self.problem.emit(problem)
        self.changed.emit(self.settings)

    @property
    def models_dir(self):
        """Folder of the loaded 3D models (zone_models next to the ini)."""
        base = self._path.parent if self._path is not None else None
        return base / zones.MODELS_DIR if base is not None else None

    def _set_limits(self, limits):
        self.limits = dict(limits) or None
        try:
            self.settings.validated(self.limits)
        except ValueError as exc:
            # A zone outside the travel protects nothing, but dropping it
            # silently would hide a wrong ini or a moved table: report it
            # and keep the zones as they are.
            self.problem.emit(f"Zones: {exc}")
            return
        # A vise on the table gets its Top Z from the travel, known now.
        placed = zones.on_table(self.settings, self.limits)
        if placed != self.settings:
            try:
                self.update(zones=placed.zones)
            except ValueError as exc:
                self.problem.emit(f"Zones: {exc}")

    def update(self, **changes):
        """Apply and save `changes` (clearance, zones); ValueError (with a
        message for the operator) leaves the zones as they were."""
        settings = zones.on_table(replace(self.settings, **changes), self.limits).validated(self.limits)
        if settings == self.settings:
            return settings
        if self._path is not None:
            try:
                zones.save_settings(self._path, settings, self.limits)
            except OSError as exc:
                raise ValueError(f"Could not save the zones: {exc}") from exc
        self.settings = settings
        self.changed.emit(settings)
        return settings

    def set_zone(self, index, zone):
        items = list(self.settings.zones)
        items[index] = zone
        return self.update(zones=tuple(items))

    def add_zone(self, zone):
        return self.update(zones=self.settings.zones + (zone,))

    def remove_zone(self, index):
        items = list(self.settings.zones)
        del items[index]
        return self.update(zones=tuple(items))

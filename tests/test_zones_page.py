# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Zones page: a vise's base stands on the machine base (On the table,
kept there when its size or height changes, off when a Top Z is set).
Runs offscreen."""

import os
import sys
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import zones  # noqa: E402
from cnc_ui.zone_settings_store import ZoneSettingsStore  # noqa: E402
from cnc_ui.widgets.zones_page import ZonesPage  # noqa: E402

LIMITS = {"X": (0.0, 480.0), "Y": (-800.0, 0.0), "Z": (-210.0, 25.0)}


class _Bridge(QObject):
    machinePositionChanged = Signal(float, float, float)
    axisLimitsChanged = Signal(object)


class ViseOnTablePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.store = ZoneSettingsStore()          # no path: nothing saved
        self.store.limits = dict(LIMITS)
        self.page = ZonesPage()
        self.page.bind(_Bridge(), self.store, None, None, None)

    def _add_vise(self, z_top, on_table=True):
        zone = replace(zones.new_zone(self.store.settings, "vise", 100, -300, 690, -148),
                       z_top=z_top, vise_on_table=on_table)
        self.store.add_zone(zone)
        self.page.select(0)
        return self.store.settings.zones[0]

    def test_an_old_vise_drops_onto_the_table(self):
        zone = self._add_vise(0.0)          # Top Z 0 from before: on the table now
        self.assertAlmostEqual(zone.z_top, -210.0 + zone.vise_height)
        self.assertFalse(self.page._on_table.isHidden())       # in place of Full height
        self.assertTrue(self.page._full_height.isHidden())
        self.assertTrue(self.page._on_table.isChecked())

    def test_limits_known_later(self):
        store = ZoneSettingsStore()
        store.update(zones=(replace(zones.new_zone(store.settings, "vise"), z_top=0.0),))
        self.assertEqual(store.settings.zones[0].z_top, 0.0)
        store._set_limits(LIMITS)
        self.assertAlmostEqual(store.settings.zones[0].z_top, -210.0 + store.settings.zones[0].vise_height)

    def test_height_and_size_keep_it_on_the_table(self):
        self._add_vise(None)
        self.page._change_zone(vise_height=120.0)
        self.assertAlmostEqual(self.store.settings.zones[0].z_top, -90.0)
        self.page._set_vise_size("4in")
        zone = self.store.settings.zones[0]
        self.assertAlmostEqual(zone.z_top, -110.0)
        layout = zones.vise_layout(zone)
        self.assertAlmostEqual(layout.bottom, -210.0)        # its base on the machine base

    def test_a_measured_top_turns_it_off(self):
        self._add_vise(None)
        self.page._change_zone(z_top=-50.0)
        zone = self.store.settings.zones[0]
        self.assertEqual((zone.z_top, zone.vise_on_table), (-50.0, False))
        self.assertFalse(self.page._on_table.isChecked())
        self.page._change_zone(vise_height=120.0)
        self.assertAlmostEqual(self.store.settings.zones[0].z_top, -50.0)
        self.page._set_on_table()                                # back on the table
        self.assertAlmostEqual(self.store.settings.zones[0].z_top, -90.0)
        self.page._set_on_table()                                # off: the Top Z stays
        self.assertEqual(self.store.settings.zones[0].vise_on_table, False)
        self.assertAlmostEqual(self.store.settings.zones[0].z_top, -90.0)


if __name__ == "__main__":
    unittest.main()

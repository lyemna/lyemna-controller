# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the HAL editor lock: [DISPLAY] HAL_EDITOR in the ini and the
Settings > Interface switch (run: python -m unittest discover tests)."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import hal_access, interface_config  # noqa: E402
from cnc_ui.radial_menu_config import APP, ORG  # noqa: E402

_KEY = "interface/hal_editor"


def _ini_value(path):
    """[DISPLAY] HAL_EDITOR as the bridge reads it (first value, comments off)."""
    section = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().upper()
        elif section == hal_access.INI_SECTION and "=" in line:
            key, _, value = line.partition("=")
            if key.strip().upper() == hal_access.INI_KEY:
                return value.strip()
    return None


class IniLockTest(unittest.TestCase):
    def test_only_a_clear_yes_allows_it(self):
        for value in ("YES", "yes", " Yes ", "TRUE", "on", "1"):
            with self.subTest(value):
                self.assertTrue(hal_access.ini_allows(value))
        for value in (None, "", "NO", "no", "0", "OFF", "YSE", "maybe", 1, True):
            with self.subTest(value):
                self.assertFalse(hal_access.ini_allows(value))

    def test_both_locks_are_needed(self):
        self.assertTrue(hal_access.section_enabled("YES", True))
        self.assertFalse(hal_access.section_enabled("YES", False))
        self.assertFalse(hal_access.section_enabled("NO", True))
        self.assertFalse(hal_access.section_enabled(None, True))
        # Only a real True from Settings, not a truthy leftover.
        self.assertFalse(hal_access.section_enabled("YES", "true"))

    @unittest.skipUnless((ROOT / "lyemna_machine.ini").is_file(), "needs the real machine's files, not in the public copy")
    def test_production_machine_has_no_hal_editor(self):
        self.assertFalse(hal_access.ini_allows(_ini_value(ROOT / "lyemna_machine.ini")))

    def test_simulation_allows_it(self):
        self.assertTrue(hal_access.ini_allows(_ini_value(ROOT / "lyemna_sim.ini")))


class SettingsSwitchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._saved = QSettings(ORG, APP).value(_KEY)
        QSettings(ORG, APP).remove(_KEY)

    def tearDown(self):
        settings = QSettings(ORG, APP)
        if self._saved is None:
            settings.remove(_KEY)
        else:
            settings.setValue(_KEY, self._saved)

    def test_off_by_default_and_saved(self):
        self.assertFalse(interface_config.load_hal_editor())
        interface_config.save_hal_editor(True)
        self.assertTrue(interface_config.load_hal_editor())
        interface_config.save_hal_editor(False)
        self.assertFalse(interface_config.load_hal_editor())
        # A hand-edited value other than "on" keeps it off.
        for value in ("true", "1", "ON", "yes"):
            QSettings(ORG, APP).setValue(_KEY, value)
            self.assertFalse(interface_config.load_hal_editor(), value)

    def test_page_switch_locked_when_ini_forbids(self):
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage  # noqa: PLC0415

        interface_config.save_hal_editor(True)
        page = InterfaceSettingsPage()
        page.set_hal_editor_allowed(False)
        self.assertFalse(page._hal_buttons[True].isEnabled())
        self.assertTrue(page._hal_buttons[False].isChecked())
        page._set_hal_editor(True)
        self.assertTrue(page._hal_buttons[False].isChecked())
        emitted = []
        page.halEditorChanged.connect(emitted.append)
        page.save()
        self.assertEqual(emitted, [])

    def test_page_switch_saves_and_signals(self):
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage  # noqa: PLC0415

        page = InterfaceSettingsPage()
        page.set_hal_editor_allowed(True)
        self.assertTrue(page._hal_buttons[False].isChecked())
        emitted = []
        page.halEditorChanged.connect(emitted.append)
        page._set_hal_editor(True)
        page.save()
        self.assertEqual(emitted, [True])
        self.assertTrue(interface_config.load_hal_editor())
        # Reset to Defaults turns it off again.
        page._reset_defaults()
        page.save()
        self.assertEqual(emitted, [True, False])
        self.assertFalse(interface_config.load_hal_editor())


class SectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_sidebar_without_and_with_hal(self):
        from cnc_ui.widgets.sidebar import SideBarWidget  # noqa: PLC0415

        self.assertNotIn("HAL", SideBarWidget()._buttons)
        self.assertIn("HAL", SideBarWidget(hal=True)._buttons)

    def test_pages_without_hal(self):
        from cnc_ui.widgets.stackside import StackSideWidget  # noqa: PLC0415

        side = StackSideWidget()
        self.assertNotIn("HAL", side.section_names)
        self.assertIsNone(side.hal_page)
        side = StackSideWidget(hal=True)
        self.assertIn("HAL", side.section_names)
        self.assertIsNotNone(side.hal_page)


if __name__ == "__main__":
    unittest.main()

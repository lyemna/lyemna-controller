# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the Settings > Interface values (run: python -m unittest discover tests)."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QSettings  # noqa: E402

from cnc_ui import interface_config  # noqa: E402
from cnc_ui.radial_menu_config import APP, ORG  # noqa: E402


class MousePresetTest(unittest.TestCase):
    def setUp(self):
        settings = QSettings(ORG, APP)
        self._saved = settings.value("interface/mouse_buttons")

    def tearDown(self):
        settings = QSettings(ORG, APP)
        if self._saved is None:
            settings.remove("interface/mouse_buttons")
        else:
            settings.setValue("interface/mouse_buttons", self._saved)

    def test_presets_use_each_action_once(self):
        for key, buttons in interface_config.MOUSE_PRESETS.items():
            with self.subTest(key):
                self.assertEqual(set(buttons), {"left", "middle", "right"})
                self.assertEqual(sorted(buttons.values()), ["orbit", "pan", "zoom"])

    def test_the_three_asked_for(self):
        presets = interface_config.MOUSE_PRESETS
        self.assertEqual(presets["middle_orbit"], {"middle": "orbit", "left": "pan", "right": "zoom"})
        self.assertEqual(presets["middle_zoom"], {"middle": "zoom", "left": "orbit", "right": "pan"})
        self.assertEqual(presets["middle_pan"], {"middle": "pan", "left": "orbit", "right": "zoom"})

    def test_save_load_and_fallback(self):
        interface_config.save_mouse_preset("middle_zoom")
        self.assertEqual(interface_config.load_mouse_preset(), "middle_zoom")
        self.assertEqual(interface_config.mouse_buttons()["middle"], "zoom")
        # A hand-edited, unknown value falls back to the default.
        QSettings(ORG, APP).setValue("interface/mouse_buttons", "upside_down")
        self.assertEqual(interface_config.load_mouse_preset(), interface_config.DEFAULT_MOUSE_PRESET)
        with self.assertRaises(ValueError):
            interface_config.save_mouse_preset("upside_down")

    def test_mouse_buttons_is_a_copy(self):
        buttons = interface_config.mouse_buttons("middle_pan")
        buttons["left"] = "zoom"
        self.assertEqual(interface_config.MOUSE_PRESETS["middle_pan"]["left"], "orbit")


class LayoutTest(unittest.TestCase):
    """Settings > Interface > Screen layout (landscape / portrait kiosk)."""

    _KEY = "interface/layout"

    def setUp(self):
        self._saved = QSettings(ORG, APP).value(self._KEY)

    def tearDown(self):
        settings = QSettings(ORG, APP)
        if self._saved is None:
            settings.remove(self._KEY)
        else:
            settings.setValue(self._KEY, self._saved)

    def test_default_is_landscape(self):
        QSettings(ORG, APP).remove(self._KEY)
        self.assertEqual(interface_config.load_layout(), "landscape")

    def test_save_load_and_fallback(self):
        interface_config.save_layout("kiosk")
        self.assertEqual(interface_config.load_layout(), "kiosk")
        # A hand-edited, unknown value falls back to the default.
        QSettings(ORG, APP).setValue(self._KEY, "sideways")
        self.assertEqual(interface_config.load_layout(), interface_config.DEFAULT_LAYOUT)
        with self.assertRaises(ValueError):
            interface_config.save_layout("sideways")

    def test_text_prompt_keyboard_only_on_touch_layouts(self):
        """A value prompt (the setup wizard's, Rename...) carries its own
        on-screen keyboard, except in the Desktop layout (a real one)."""
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415

        from cnc_ui.widgets.keyboard import OnScreenKeyboardWidget  # noqa: PLC0415
        from cnc_ui.widgets.message_dialog import TextPromptDialog  # noqa: PLC0415

        QApplication.instance() or QApplication([])
        for layout, has_keyboard in (("landscape", True), ("kiosk", True), ("desktop", False)):
            with self.subTest(layout):
                interface_config.save_layout(layout)
                dialog = TextPromptDialog(None, "Highest position", "mm:", "1200")
                self.assertEqual(bool(dialog.findChildren(OnScreenKeyboardWidget)), has_keyboard)
                dialog.deleteLater()


class HorizontalSideBarTest(unittest.TestCase):
    """The kiosk's row of section buttons fits a 1080 px wide screen."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415

        cls.app = QApplication.instance() or QApplication([])

    def test_row_fits_portrait_width(self):
        from cnc_ui.widgets.sidebar import SideBarWidget  # noqa: PLC0415

        # With the HAL section too: the most buttons the row can get.
        bar = SideBarWidget(horizontal=True, hal=True)
        hint = bar.minimumSizeHint()
        self.assertLessEqual(hint.width(), 1080 - 4)
        self.assertLessEqual(hint.height(), 70)
        bar.set_active_section("Tools")
        self.assertTrue(bar._buttons["Tools"].isChecked())


if __name__ == "__main__":
    unittest.main()

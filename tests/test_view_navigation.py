# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""3D view navigation and where the tool drawing settings live.

- The mouse preset (Settings > Interface) decides the buttons in Orbit
  mode only; with Pan or Zoom picked on screen, a left drag does that.
- Settings > 3D View has the Tools settings as a tab (no longer under
  Machine).
"""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import interface_config  # noqa: E402
from cnc_ui.widgets.viewport3d import ModalInteractorStyle  # noqa: E402


class _Interactor:
    def GetEventPosition(self):
        return (10, 10)


class _Style(ModalInteractorStyle):
    """Records the drag instead of moving a camera."""

    def __init__(self, buttons):
        super().__init__(buttons)
        self.started = []

    def GetInteractor(self):
        return _Interactor()

    def FindPokedRenderer(self, _x, _y):
        pass

    def StartPan(self):
        self.started.append("pan")

    def StartDolly(self):
        self.started.append("zoom")

    def EndPan(self):
        pass

    def EndDolly(self):
        pass


def _action(preset, mode, button, touch=False):
    style = _Style(interface_config.mouse_buttons(preset))
    style.set_mode(mode)
    style.touch = touch
    style._press(button)
    action = style._drag[1]
    style._release(button)
    return action


class MouseModeTest(unittest.TestCase):
    def test_orbit_mode_follows_the_preset(self):
        for preset, buttons in interface_config.MOUSE_PRESETS.items():
            for button, action in buttons.items():
                with self.subTest(preset=preset, button=button):
                    self.assertEqual(_action(preset, "orbit", button), action)

    def test_left_drag_follows_pan_and_zoom_mode(self):
        for preset in interface_config.MOUSE_PRESETS:
            for mode in ("pan", "zoom"):
                with self.subTest(preset=preset, mode=mode):
                    self.assertEqual(_action(preset, mode, "left"), mode)

    def test_other_buttons_keep_the_preset_in_pan_and_zoom(self):
        buttons = interface_config.MOUSE_PRESETS["middle_orbit"]
        for mode in ("pan", "zoom"):
            self.assertEqual(_action("middle_orbit", mode, "middle"), buttons["middle"])
            self.assertEqual(_action("middle_orbit", mode, "right"), buttons["right"])

    def test_finger_still_follows_the_mode(self):
        self.assertEqual(_action("middle_orbit", "orbit", "left", touch=True), "orbit")
        self.assertEqual(_action("middle_orbit", "zoom", "left", touch=True), "zoom")


class SettingsTabsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_tools_is_a_tab_of_3d_view(self):
        from cnc_ui.widgets.settings_dialog import SettingsDialog
        dialog = SettingsDialog()
        self.assertNotIn("Tools", dialog._category_index)
        tabs = dialog._viewport_page._tabs
        self.assertEqual([tabs.tabText(i) for i in range(tabs.count())],
                         ["Visibility", "Global", "Camera", "Colors", "Tools"])
        self.assertIs(tabs.widget(4), dialog.tools_page)
        # Opening "Tools" lands on the 3D View page's Tools tab.
        from PySide6.QtWidgets import QWidget
        host = QWidget()
        host.resize(1910, 1010)
        dialog.open_over(host, "Tools")
        self.assertIs(tabs.currentWidget(), dialog.tools_page)
        self.assertEqual(dialog._nav_list.currentRow(), dialog._category_index["3D View"])
        dialog.close_overlay()


if __name__ == "__main__":
    unittest.main()

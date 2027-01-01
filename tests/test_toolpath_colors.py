# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Path colours picked in Settings > 3D View > Colors (toolpath_colors.py):
validation, per-theme storage, theme.py applying them and the page."""

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from cnc_ui import theme, toolpath_colors


class _TempSettings:
    """toolpath_colors' QSettings pointed at a throwaway ini file, so the
    user's own settings are never touched."""

    def __enter__(self):
        fd, self.path = tempfile.mkstemp(suffix=".ini")
        os.close(fd)
        path = self.path
        self._patch = mock.patch.object(
            toolpath_colors, "QSettings",
            lambda *_args: QSettings(path, QSettings.IniFormat),
        )
        self._patch.start()
        return self

    def __exit__(self, *_exc):
        self._patch.stop()
        os.remove(self.path)


class StoreTest(unittest.TestCase):
    def test_round_trip_per_theme(self):
        with _TempSettings():
            toolpath_colors.save("Blue", {"feed": "#AABBCC", "rapid": None})
            self.assertEqual(toolpath_colors.load("Blue"), {"feed": "#aabbcc"})
            self.assertEqual(toolpath_colors.load("White"), {})

    def test_save_replaces(self):
        with _TempSettings():
            toolpath_colors.save("Blue", {"feed": "#aabbcc"})
            toolpath_colors.save("Blue", {"tls": "#010203"})
            self.assertEqual(toolpath_colors.load("Blue"), {"tls": "#010203"})

    def test_bad_input_refused_before_writing(self):
        with _TempSettings():
            toolpath_colors.save("Blue", {"feed": "#aabbcc"})
            for colors in ({"feed": "red"}, {"feed": "#12345"}, {"nope": "#123456"},
                           {"feed": "#123456;x"}):
                with self.assertRaises(ValueError):
                    toolpath_colors.save("Blue", colors)
            self.assertEqual(toolpath_colors.load("Blue"), {"feed": "#aabbcc"})
            with self.assertRaises(ValueError):
                toolpath_colors.load("../general")

    def test_junk_in_the_file_is_ignored(self):
        with _TempSettings() as temp:
            raw = QSettings(temp.path, QSettings.IniFormat)
            raw.setValue("toolpath_colors/Blue/feed", "javascript:1")
            raw.setValue("toolpath_colors/Blue/tls", "#00ff00")
            raw.sync()
            self.assertEqual(toolpath_colors.load("Blue"), {"tls": "#00ff00"})

    def test_every_key_has_a_theme_default(self):
        keys = {key for key, _label in toolpath_colors.KEYS}
        self.assertEqual(keys, set(theme.TOOLPATH_COLOR_DEFAULTS))

    def test_slot_colours(self):
        self.assertGreaterEqual(theme.SLOT_COLOR_COUNT, 8)
        self.assertEqual(len(toolpath_colors.SLOT_KEYS), theme.SLOT_COLOR_COUNT)
        self.assertEqual(len(theme.SLOT_COLORS), theme.SLOT_COLOR_COUNT)
        self.assertEqual(len(set(theme.SLOT_COLORS)), theme.SLOT_COLOR_COUNT)


class ThemeTest(unittest.TestCase):
    def test_saved_colour_overrides_default(self):
        with mock.patch.object(toolpath_colors, "load", return_value={"feed": "#123456"}):
            colors = theme._toolpath_colors()
        self.assertEqual(colors["feed"], "#123456")
        self.assertEqual(colors["rapid"], theme.TOOLPATH_COLOR_DEFAULTS["rapid"])

    def test_ui_orange_does_not_follow_rapid(self):
        self.assertEqual(theme.START_LINE_ORANGE, theme.UI_ORANGE)
        self.assertEqual(theme.HOME_NEEDED_COLOR, theme.UI_ORANGE)


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pick_save_and_default(self):
        from cnc_ui.widgets.viewport3d_settings_page import Viewport3DSettingsPage
        with _TempSettings(), \
                mock.patch("cnc_ui.widgets.viewport3d_settings_page.save_visibility"), \
                mock.patch("cnc_ui.widgets.viewport3d_settings_page.save_globals"):
            page = Viewport3DSettingsPage()
            changed = []
            page.toolpathColorsChanged.connect(lambda: changed.append(True))
            page.save()
            self.assertEqual(changed, [])  # nothing changed, no rebuild

            page._set_color("feed", "#ABCDEF")
            self.assertTrue(page._default_buttons["feed"].isEnabled())
            page.save()
            self.assertEqual(changed, [True])
            self.assertEqual(toolpath_colors.load(theme.ACTIVE_UI_THEME), {"feed": "#abcdef"})

            page._set_color("feed", None)
            self.assertFalse(page._default_buttons["feed"].isEnabled())
            page.revert()  # Close drops it
            self.assertEqual(page._colors, {"feed": "#abcdef"})


if __name__ == "__main__":
    unittest.main()

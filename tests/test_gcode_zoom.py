# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Program page text zoom and the sidebar icon set."""
import os
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from cnc_ui import gcode_editor_config as cfg


class ClampZoomTest(unittest.TestCase):
    def test_range_and_bad_values(self):
        self.assertEqual(cfg.clamp_zoom(130), 130)
        self.assertEqual(cfg.clamp_zoom("140"), 140)
        self.assertEqual(cfg.clamp_zoom(10), cfg.ZOOM_MIN)
        self.assertEqual(cfg.clamp_zoom(999), cfg.ZOOM_MAX)
        for bad in (None, "x", float("inf"), float("nan"), [1]):
            self.assertEqual(cfg.clamp_zoom(bad), cfg.ZOOM_DEFAULT, bad)

    def test_unknown_view_refused(self):
        with self.assertRaises(ValueError):
            cfg.load_zoom("other")
        with self.assertRaises(ValueError):
            cfg.save_zoom("../x", 100)


class ZoomBarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # Keep the user's real settings out of the test.
        self.saved = {}
        patches = [
            mock.patch.object(cfg, "load_zoom", side_effect=lambda view: self.saved.get(view, 100)),
            mock.patch.object(cfg, "save_zoom", side_effect=lambda view, v: self.saved.__setitem__(view, v)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        from cnc_ui.widgets.gcode_editor import GcodeEditor, GcodeZoomBar
        self.editor = GcodeEditor(read_only=True)
        self.editor.set_font("Monospace", 10)
        self.bar = GcodeZoomBar(self.editor, "viewer")

    def test_buttons_step_and_scale_font(self):
        self.bar.zoom_in()
        self.bar.zoom_in()
        self.assertEqual(self.editor.zoom(), 120)
        self.assertAlmostEqual(self.editor.font().pointSizeF(), 12.0)
        self.assertEqual(self.saved["viewer"], 120)
        self.bar.zoom_out()
        self.assertEqual(self.editor.zoom(), 110)

    def test_limits(self):
        for _ in range(40):
            self.bar.zoom_in()
        self.assertEqual(self.editor.zoom(), cfg.ZOOM_MAX)
        self.assertEqual(self.bar._slider.value(), self.bar._slider.maximum())
        for _ in range(40):
            self.bar.zoom_out()
        self.assertEqual(self.editor.zoom(), cfg.ZOOM_MIN)
        self.assertEqual(self.bar._slider.value(), self.bar._slider.minimum())

    def test_settings_font_change_keeps_zoom(self):
        self.bar.zoom_in()
        self.editor.set_font("Monospace", 20)
        self.assertAlmostEqual(self.editor.font().pointSizeF(), 22.0)


class SidebarIconsTest(unittest.TestCase):
    def test_every_sidebar_icon_exists(self):
        # The sections' icons live in sidebar_config (Settings › Sidebar).
        from cnc_ui.sidebar_config import BUILTIN_SECTIONS

        icons_dir = Path("cnc_ui/icons")
        names = [icon for _name, icon in BUILTIN_SECTIONS]
        self.assertEqual(len(names), 13)
        self.assertEqual(len(set(names)), 13)  # no two sections share an icon
        for name in names:
            self.assertTrue((icons_dir / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()

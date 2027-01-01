# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings > Design > Viewport: the checked values (design_view_config),
the colours they name (theme.py) and the Settings page."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import design_view_config as config  # noqa: E402
from cnc_ui.theme import CAD_DIMENSION_COLORS, CAD_PANEL_LOOKS, CAD_SKETCH_COLORS, cad_sketch_halo  # noqa: E402


class CleanTest(unittest.TestCase):
    def test_defaults_and_bad_values(self):
        self.assertEqual(config.clean({}), config.DEFAULTS)
        self.assertEqual(config.clean(None), config.DEFAULTS)
        bad = {"panel_look": "pink", "sketch_color": "#ffffff", "sketch_line_px": "nan", "dimension_color": 3, "dimension_text_px": "huge", "toolbar_place": None,
               "properties_look": "gray"}
        self.assertEqual(config.DEFAULTS["properties_look"], "theme")
        self.assertEqual(config.clean(bad), config.DEFAULTS)
        self.assertEqual([config.clean({"sketch_line_px": v})["sketch_line_px"] for v in (0, 99, "2.4", True, "inf")],
                         [1.0, 5.0, 2.5, 1.5, 1.5])
        self.assertEqual(config.clean({"dimension_text_px": 999})["dimension_text_px"], config.TEXT_PX_MAX)
        self.assertEqual(config.clean({"dimension_text_px": True})["dimension_text_px"],
                         config.DEFAULTS["dimension_text_px"])
        self.assertEqual(config.clean({"dimension_text_px": "18"})["dimension_text_px"], 18)   # QSettings text

    def test_every_choice_has_its_colours(self):
        for key, _label in config.DIMENSION_COLORS:
            self.assertIn(key, CAD_DIMENSION_COLORS)
        self.assertEqual({key for key, _label in config.SKETCH_COLORS}, set(CAD_SKETCH_COLORS))
        # A dark edge round a light line, a light one round a dark line.
        self.assertNotEqual(cad_sketch_halo(CAD_SKETCH_COLORS["white"]), cad_sketch_halo(CAD_SKETCH_COLORS["dark"]))
        roles = {"panel_bg", "button_bg", "button_hover", "border", "text", "text_strong", "text_muted",
                 "disabled_bg", "disabled_text", "disabled_border"}
        for key, _label in config.PANEL_LOOKS:
            if key != "theme":
                self.assertEqual(set(CAD_PANEL_LOOKS[key]), roles)

    def test_listeners_told_and_dropped(self):
        seen = []

        class View:
            def on_change(self, values):
                seen.append(values)

        view = View()
        config.add_listener(view.on_change)
        config._notify(config.DEFAULTS)
        self.assertEqual(seen, [config.DEFAULTS])
        del view
        config._notify(config.DEFAULTS)                      # gone: not called, forgotten
        self.assertEqual(len(seen), 1)


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_shown_saved_only_when_changed(self):
        from cnc_ui.widgets.design_settings_page import DesignSettingsPage

        stored = dict(config.DEFAULTS)
        with mock.patch.object(config, "load", side_effect=lambda: dict(stored)), \
                mock.patch.object(config, "save") as save:
            page = DesignSettingsPage()
            self.assertEqual(page.values(), config.DEFAULTS)
            page.save()
            save.assert_not_called()
            self.assertFalse(hasattr(page._panel_look, "currentData"))   # no Panel Colour row
            page._dim_px.setValue(22)
            page._sketch_px.setValue(2.5)
            page._sketch_color.setCurrentIndex(page._sketch_color.findData("yellow"))
            page._toolbar.setCurrentIndex(page._toolbar.findData("top"))
            page._properties.setCurrentIndex(page._properties.findData("white"))
            page.save()
            save.assert_called_once_with(dict(config.DEFAULTS, dimension_text_px=22, toolbar_place="top", sketch_color="yellow", sketch_line_px=2.5,
                                              properties_look="white"))
            page.revert()                                   # Close: back to what is stored
            self.assertEqual(page.values(), config.DEFAULTS)


if __name__ == "__main__":
    unittest.main()

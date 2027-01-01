# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings > 3D View > Global > Panel Colour: the saved choice
(viewport_config), the restyling (widgets/panel_look.py), the Theme
page, the Design view sharing it and the 3D view's bars."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QFrame, QPushButton, QVBoxLayout  # noqa: E402

from cnc_ui import viewport_config  # noqa: E402
from cnc_ui.design_view_config import PANEL_LOOKS  # noqa: E402
from cnc_ui.theme import (  # noqa: E402
    ACCENT, BUTTON_BG, CAD_PANEL_LOOKS, PANEL_STYLE, TEXT_COLOR, TOGGLE_STYLE,
)
from cnc_ui.widgets import panel_look  # noqa: E402


def setUpModule():
    global _app
    _app = QApplication.instance() or QApplication([])


class SettingTest(unittest.TestCase):
    def test_choices(self):
        keys = [key for key, _label in PANEL_LOOKS]
        self.assertEqual(keys[0], "theme")
        # White for the dark themes, dark for the White theme.
        self.assertIn("white", keys)
        self.assertIn("dark", keys)
        # White by default: the camera buttons stand out over the scene.
        self.assertEqual(viewport_config.DEFAULT_GLOBALS["panel_look"], "white")
        from cnc_ui import design_view_config
        self.assertEqual(design_view_config.DEFAULTS["panel_look"], "white")

    def test_bad_values_take_the_default(self):
        for bad in ("pink", None, 3, "", "WHITE"):
            self.assertEqual(viewport_config.clean_panel_look(bad), "white")
        self.assertEqual(viewport_config.clean_panel_look("dark"), "dark")


class RestyleTest(unittest.TestCase):
    def test_theme_look_changes_nothing(self):
        self.assertEqual(panel_look.look_colors("theme"), {})
        self.assertEqual(panel_look.look_colors("pink"), {})
        self.assertEqual(panel_look.restyle(TOGGLE_STYLE, {}), TOGGLE_STYLE)

    def test_neutral_colours_swapped_accent_kept(self):
        white = CAD_PANEL_LOOKS["white"]
        sheet = panel_look.restyle(TOGGLE_STYLE, panel_look.look_colors("white"))
        normal, checked = sheet.split("QPushButton:checked")[:2]
        self.assertIn(white["button_bg"], normal)
        self.assertIn(white["text"], normal)
        self.assertNotIn(BUTTON_BG, normal)
        # The checked button stays on the theme's accent, with its text.
        self.assertIn(ACCENT, checked.split("}")[0])
        self.assertNotIn(white["text"], checked.split("}")[0])

    def test_back_to_the_theme(self):
        frame = QFrame()
        frame.setStyleSheet(PANEL_STYLE)
        button = QPushButton("Top", frame)
        button.setStyleSheet(TOGGLE_STYLE)
        QVBoxLayout(frame).addWidget(button)
        dark = CAD_PANEL_LOOKS["dark"]
        panel_look.apply_look(frame, panel_look.look_colors("white"))
        panel_look.apply_look(frame, panel_look.look_colors("dark"))
        self.assertIn(dark["button_bg"], button.styleSheet())
        self.assertIn(dark["panel_bg"], frame.styleSheet())
        panel_look.apply_look(frame, {})
        self.assertEqual(button.styleSheet(), TOGGLE_STYLE)
        self.assertEqual(frame.styleSheet(), PANEL_STYLE)


    def test_desktop_layout_small_text(self):
        # The Desktop layout's small-text helper redoes each style from its
        # own copy: the look must survive it (it once put the theme's
        # colours back on every button but the tool slots).
        from cnc_ui import ui_density
        floor = ui_density._TextFloor()
        floor.set_scale(_app, 0.8)
        try:
            frame = QFrame()
            button = QPushButton("Top", frame)
            button.setStyleSheet(TOGGLE_STYLE + " QPushButton { font-size: 10px; }")
            frame.setAttribute(Qt.WA_DontShowOnScreen)
            frame.show()
            self.assertIn("lyemna-text", button.styleSheet())    # raised
            white = CAD_PANEL_LOOKS["white"]
            panel_look.apply_look(frame, panel_look.look_colors("white"))
            self.assertIn(white["button_bg"], button.styleSheet())
            self.assertIn("font-size: 13px", button.styleSheet())
            panel_look.apply_look(frame, panel_look.look_colors("dark"))
            self.assertIn(CAD_PANEL_LOOKS["dark"]["button_bg"], button.styleSheet())
            panel_look.apply_look(frame, {})
            self.assertIn(BUTTON_BG, button.styleSheet())
            self.assertNotIn(white["button_bg"], button.styleSheet())
            frame.close()
        finally:
            floor.set_scale(_app, 1.0)


class ThemePageTest(unittest.TestCase):
    """Settings > Theme > 3D View Panels: preview cards, saved at Save."""

    def test_cards_and_save(self):
        from cnc_ui.widgets import theme_settings_page as page_module
        stored = dict(viewport_config.DEFAULT_GLOBALS)
        with mock.patch.object(page_module.viewport_config, "load_globals", side_effect=lambda: dict(stored)), \
             mock.patch.object(page_module.viewport_config, "save_globals", side_effect=stored.update), \
             mock.patch.object(page_module.keyboard_themes, "save_theme_name"), \
             mock.patch.object(page_module.theme, "save_ui_theme_name"):
            page = page_module.ThemeSettingsPage()
            self.assertEqual(set(page._look_cards), {key for key, _label in PANEL_LOOKS})
            self.assertEqual(page.selected_panel_look(), "white")
            seen = []
            page.panelLookChanged.connect(seen.append)
            page._look_cards["dark"].setChecked(True)
            page.save()
            page.save()                       # nothing new: no second signal
            self.assertEqual(stored["panel_look"], "dark")
            self.assertEqual(seen, ["dark"])
            page._look_cards["white"].setChecked(True)
            page.revert()                     # the saved one again
            self.assertEqual(page.selected_panel_look(), "dark")
            page.reset_to_defaults()
            self.assertEqual(page.selected_panel_look(), "white")


class SharedWithDesignTest(unittest.TestCase):
    """One Panel Colour: the Design view reads the machine view's and is
    told when the Theme page saves it."""

    def setUp(self):
        import tempfile
        from PySide6.QtCore import QSettings
        self._dir = tempfile.TemporaryDirectory()
        path = str(Path(self._dir.name) / "settings.ini")
        self._settings = lambda *_args: QSettings(path, QSettings.IniFormat)

    def tearDown(self):
        self._dir.cleanup()

    def test_design_reads_and_hears_the_shared_look(self):
        from cnc_ui import design_view_config
        with mock.patch.object(design_view_config, "QSettings", self._settings), \
             mock.patch.object(viewport_config, "QSettings", self._settings):
            self.assertEqual(design_view_config.load()["panel_look"], "white")
            heard = []

            class View:                       # a Design view listening
                def on_values(self, values):
                    heard.append(values["panel_look"])
            view = View()
            design_view_config.add_listener(view.on_values)
            viewport_config.save_globals({"panel_look": "dark"})
            design_view_config.panel_look_changed()
            self.assertEqual(heard, ["dark"])
            self.assertEqual(design_view_config.load()["panel_look"], "dark")
            # The Design page's own Save keeps it (it isn't its setting).
            saved = design_view_config.save(dict(design_view_config.DEFAULTS, dimension_text_px=20))
            self.assertEqual(saved["panel_look"], "dark")
            self.assertEqual(viewport_config.load_globals()["panel_look"], "dark")
            del view


class SettingsDialogPageTest(unittest.TestCase):
    def test_interface_first_then_the_last_page(self):
        import tempfile
        from PySide6.QtCore import QSettings
        from cnc_ui.widgets import settings_dialog
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "settings.ini")
            with mock.patch.object(settings_dialog, "QSettings", lambda *_a: QSettings(path, QSettings.IniFormat)):
                self.assertEqual(settings_dialog.load_last_page(), "Interface")
                settings_dialog.save_last_page("Theme")
                self.assertEqual(settings_dialog.load_last_page(), "Theme")
                settings_dialog.save_last_page(None)          # ignored
                self.assertEqual(settings_dialog.load_last_page(), "Theme")


class BarsTest(unittest.TestCase):
    def test_bar_has_no_colour_and_is_cut_to_its_buttons(self):
        from cnc_ui.widgets import viewport3d
        bar = QFrame()
        bar.setObjectName("leftCenterViewportPanel")
        viewport3d._buttons_only(bar)
        self.assertIn("transparent", bar.styleSheet())
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for name in ("Orbit", "Pan"):
            button = QPushButton(name)
            button.setFixedSize(40, 30)
            layout.addWidget(button)
        layout.addSpacing(8)                  # the gap before Fit
        fit = QPushButton("Fit")
        fit.setFixedSize(40, 30)
        layout.addWidget(fit)
        bar.adjustSize()
        layout.activate()
        viewport3d._clip_to_buttons(bar)
        mask = bar.mask()
        self.assertTrue(mask.contains(fit.geometry().center()))
        gap = fit.geometry().top() - 4
        self.assertFalse(mask.contains(fit.geometry().center().__class__(20, gap)))


if __name__ == "__main__":
    unittest.main()

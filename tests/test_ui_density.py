# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Desktop layout: Qt's scale for the run, the readable-text floor
(cnc_ui/ui_density.py) and the layout setting around them."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from cnc_ui import display_rotation, interface_config, ui_density

app = QApplication.instance() or QApplication([])


class EnvironmentTest(unittest.TestCase):
    def test_desktop_sets_qt_scale(self):
        env = {}
        self.assertEqual(ui_density.configure_environment("desktop", 100, env), ui_density.SCALE)
        self.assertEqual(float(env["QT_SCALE_FACTOR"]), ui_density.SCALE)
        self.assertEqual(ui_density.scale(env), ui_density.SCALE)
        self.assertTrue(ui_density.active(env))

    def test_touch_layouts_full_size(self):
        for layout in ("landscape", "kiosk", "unknown"):
            env = {"LYEMNA_UI_SCALE": "0.8", "LYEMNA_DESKTOP": "1"}  # left from a Desktop run
            self.assertEqual(ui_density.configure_environment(layout, 100, env), 1.0)
            self.assertNotIn("QT_SCALE_FACTOR", env)
            self.assertEqual(ui_density.scale(env), 1.0)
            self.assertFalse(ui_density.active(env))

    def test_zoom_in_every_layout(self):
        for layout, expected in (("landscape", 1.2), ("kiosk", 0.7), ("desktop", 0.8 * 1.2)):
            env = {}
            zoom = 70 if layout == "kiosk" else 120
            self.assertAlmostEqual(ui_density.configure_environment(layout, zoom, env), expected)
            self.assertAlmostEqual(float(env["QT_SCALE_FACTOR"]), expected)
            self.assertAlmostEqual(ui_density.scale(env), expected)

    def test_restart_takes_the_new_zoom(self):
        env = {}
        ui_density.configure_environment("landscape", 120, env)
        # Restart now hands this environment on: ours, not set by hand.
        self.assertAlmostEqual(ui_density.configure_environment("landscape", 90, env), 0.9)
        self.assertEqual(ui_density.configure_environment("landscape", 100, env), 1.0)
        self.assertNotIn("QT_SCALE_FACTOR", env)

    def test_scale_set_by_hand_is_kept(self):
        env = {"QT_SCALE_FACTOR": "1.5"}
        self.assertEqual(ui_density.configure_environment("desktop", 120, env), 1.0)
        self.assertEqual(env["QT_SCALE_FACTOR"], "1.5")
        self.assertFalse(ui_density.active(env))

    def test_bad_values_mean_full_size(self):
        for value in ("abc", "0", "-1", "nan", "inf", "3"):
            self.assertEqual(ui_density.scale({"LYEMNA_UI_SCALE": value}), 1.0)
        env = {}
        self.assertEqual(ui_density.configure_environment("landscape", "nan", env), 1.0)

    def test_touch_px(self):
        self.assertEqual(ui_density.touch_px(40, {"LYEMNA_DESKTOP": "1"}), 50)
        self.assertEqual(ui_density.touch_px(40, {}), 40)


class ZoomSettingTest(unittest.TestCase):
    def setUp(self):
        self._settings = QSettings(interface_config.ORG, interface_config.APP)
        self._saved = self._settings.value("interface/zoom")

    def tearDown(self):
        if self._saved is None:
            self._settings.remove("interface/zoom")
        else:
            self._settings.setValue("interface/zoom", self._saved)

    def test_clamp(self):
        c = interface_config.clamp_zoom
        self.assertEqual(c(114), 110)
        self.assertEqual(c(10), interface_config.ZOOM_MIN)
        self.assertEqual(c(900), interface_config.ZOOM_MAX)
        for bad in ("x", None, float("nan"), float("inf")):
            self.assertEqual(c(bad), interface_config.DEFAULT_ZOOM)

    def test_round_trip(self):
        interface_config.save_zoom(130)
        self.assertEqual(interface_config.load_zoom(), 130)
        self._settings.setValue("interface/zoom", "huge")
        self.assertEqual(interface_config.load_zoom(), interface_config.DEFAULT_ZOOM)

    def test_settings_page(self):
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage
        interface_config.save_zoom(100)
        page = InterfaceSettingsPage()
        got = []
        page.zoomChanged.connect(got.append)
        page._zoom_more_btn.click()
        self.assertEqual(page._zoom_value.text(), "110 %")
        self.assertEqual(interface_config.load_zoom(), 100)  # only at Save
        page.save()
        self.assertEqual((got, interface_config.load_zoom()), ([110], 110))
        page._set_zoom(interface_config.ZOOM_MAX)
        self.assertFalse(page._zoom_more_btn.isEnabled())

    def test_note(self):
        from PySide6.QtWidgets import QWidget
        from cnc_ui.widgets.zoom_note import ZoomNote
        host = QWidget()
        host.resize(800, 600)
        for can_restart in (True, False):
            note = ZoomNote(host, 120, can_restart)
            note.show_percent(120)
            self.assertIn("120 %", note.label.text())
            self.assertEqual(note.restart_btn.isVisibleTo(note), can_restart)
            asked = []
            note.restartRequested.connect(lambda: asked.append(True))
            note.restart_btn.click()
            self.assertEqual(asked, [True])


class TextFloorTest(unittest.TestCase):
    def test_small_text_raised_never_past_touch_size(self):
        # 8 px at 0.8 is 6.4 px on screen: back to its touch size, 10.
        self.assertAlmostEqual(ui_density.raised_text_px(8, 0.8), 10)
        # 12 px is 9.6 on screen: up to the 11 px floor.
        self.assertAlmostEqual(ui_density.raised_text_px(12, 0.8), 13.75)
        self.assertEqual(ui_density.raised_text_px(16, 0.8), 16)  # 12.8 on screen
        self.assertEqual(ui_density.raised_text_px(8, 1.0), 8)

    def test_stylesheet(self):
        text = ui_density.raise_stylesheet_text(
            "QLabel { font-size: 11px; padding: 6px; } QPushButton { font: 600 18px; }", 0.8
        )
        self.assertIn("font-size: 14px", text)
        self.assertIn("padding: 6px", text)      # sizes are Qt's scale's job
        self.assertIn("font: 600 18px", text)    # large enough already
        self.assertEqual(ui_density.raise_stylesheet_text(text, 0.8), text)
        self.assertEqual(ui_density.raise_stylesheet_text("", 0.8), "")

    def test_points(self):
        text = ui_density.raise_stylesheet_text("QLabel { font-size: 8pt; }", 0.8)
        self.assertIn("font-size: 14px", text)   # 8 pt = 10.7 px, on screen 8.5

    def test_full_scale_untouched(self):
        source = "QLabel { font-size: 8px; }"
        self.assertEqual(ui_density.raise_stylesheet_text(source, 1.0), source)

    def _floor(self, scale=0.8):
        """A text floor in place for this test, Qt's own setters after it."""
        floor = ui_density._TextFloor()
        self.addCleanup(floor.set_scale, app, 1.0)
        floor.set_scale(app, scale)
        return floor

    def test_raised_as_it_is_set(self):
        self._floor()
        label = QLabel("Home")
        label.setStyleSheet("QLabel { font-size: 10px; }")
        self.assertIn("font-size: 13px", label.styleSheet())
        self.assertEqual(ui_density.own_stylesheet(label), "QLabel { font-size: 10px; }")
        # A stylesheet the code sets later (a state colour) too, once.
        label.setStyleSheet("QLabel { color: red; font-size: 9px; }")
        self.assertIn("font-size: 12px", label.styleSheet())
        label.setStyleSheet(label.styleSheet())     # read back and set again
        self.assertIn("font-size: 12px", label.styleSheet())
        self.assertEqual(label.styleSheet().count("lyemna-text"), 1)
        label.setStyleSheet("")
        self.assertEqual(label.styleSheet(), "")

    def test_rules_added_to_the_style_read_back(self):
        # viewport3d._use_small_text: its size must win over the first one.
        self._floor()
        label = QLabel("Top")
        label.setStyleSheet("QLabel { font-size: 12px; }")
        label.setStyleSheet(label.styleSheet() + " QLabel { font-size: 9px; }")
        self.assertEqual(ui_density.own_stylesheet(label),
                         "QLabel { font-size: 12px; } QLabel { font-size: 9px; }")
        self.assertTrue(label.styleSheet().endswith("QLabel { font-size: 12px; }/*lyemna-text*/"))

    def test_font_set_on_a_widget(self):
        self._floor()
        plain = QLabel("Slot")
        font = plain.font()
        font.setPixelSize(8)
        plain.setFont(font)
        self.assertEqual(plain.font().pixelSize(), 10)
        # Read back, made bold and set again: not raised a second time.
        font = plain.font()
        font.setBold(True)
        plain.setFont(font)
        self.assertEqual(plain.font().pixelSize(), 10)
        self.assertTrue(plain.font().bold())
        font.setPixelSize(20)       # a new size, large enough already
        plain.setFont(font)
        self.assertEqual(plain.font().pixelSize(), 20)
        plain.setFont("Monospace")  # Qt takes a family name too
        self.assertEqual(plain.font().family(), "Monospace")

    def test_styled_once_and_no_application_filter(self):
        # Restyling after Qt's own pass doubled the start, and doing it
        # inside setStyleSheet crashed the controller (project_bar's tabs).
        from unittest import mock

        real, calls = ui_density._QT_SET_STYLE, []

        def counted(widget, text):
            calls.append(text)
            real(widget, text)

        with mock.patch.object(ui_density, "_QT_SET_STYLE", counted), \
                mock.patch.object(QApplication, "installEventFilter") as install_filter:
            self._floor()
            label = QLabel("x")
            calls.clear()
            label.setStyleSheet("QLabel { font-size: 9px; }")
            label.setAttribute(Qt.WA_DontShowOnScreen)
            label.show()
            app.processEvents()
            label.close()
        self.assertEqual(len(calls), 1)
        install_filter.assert_not_called()

    def test_machine_panel_builds(self):
        # A QTabWidget's tab bar must still come back as a QTabBar (the
        # Machine panel's console tabs, "no attribute 'setTabButton'").
        from cnc_ui.interface_config import app_stylesheet
        from cnc_ui.widgets.machine_panel import MachinePanel

        app_style = app.styleSheet()
        self.addCleanup(app.setStyleSheet, app_style)
        app.setStyleSheet(app_stylesheet())
        self._floor()
        holder = QWidget()
        self.addCleanup(holder.deleteLater)
        MachinePanel(holder)

    def test_another_scale_starts_from_the_source(self):
        floor = self._floor(1.0)
        label = QLabel("Home")
        label.setStyleSheet("QLabel { font-size: 10px; }")
        self.assertEqual(label.styleSheet(), "QLabel { font-size: 10px; }")  # full size
        floor.set_scale(app, 0.8)
        self.assertIn("font-size: 13px", label.styleSheet())
        floor.set_scale(app, 0.6)   # from 10 px again, not from 13
        self.assertIn("font-size: 17px", label.styleSheet())
        floor.set_scale(app, 1.2)
        self.assertEqual(label.styleSheet(), "QLabel { font-size: 10px; }")
        self.assertIs(QWidget.setStyleSheet, ui_density._QT_SET_STYLE)

    def test_loaded_again_keeps_qts_setters(self):
        # A theme change may load the module again while the raising
        # setters are in place: it must not take them for Qt's.
        import importlib.util

        self._floor()
        spec = importlib.util.spec_from_file_location("ui_density_again", ui_density.__file__)
        again = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(again)
        self.assertIs(again._QT_SET_STYLE, ui_density._QT_SET_STYLE)
        self.assertIs(again._QT_SET_FONT, ui_density._QT_SET_FONT)


class ScaleTest(unittest.TestCase):
    def test_scale_for(self):
        self.assertAlmostEqual(ui_density.scale_for("desktop", 120), 0.96)
        self.assertEqual(ui_density.scale_for("landscape", 100), 1.0)
        self.assertEqual(ui_density.scale_for("kiosk", "bad"), 1.0)
        self.assertEqual(ui_density.scale_for("landscape", 900), 1.5)


class LayoutSettingTest(unittest.TestCase):
    def setUp(self):
        self._settings = QSettings(interface_config.ORG, interface_config.APP)
        self._saved = self._settings.value("interface/layout")

    def tearDown(self):
        if self._saved is None:
            self._settings.remove("interface/layout")
        else:
            self._settings.setValue("interface/layout", self._saved)

    def test_desktop_saved(self):
        interface_config.save_layout("desktop")
        self.assertEqual(interface_config.load_layout(), "desktop")
        self.assertTrue(interface_config.is_desktop())
        interface_config.save_layout("landscape")
        self.assertFalse(interface_config.is_desktop())

    def test_no_onscreen_keyboard_in_desktop(self):
        for mode in interface_config.KEYBOARD_MODES:
            self.assertEqual(interface_config.effective_keyboard_mode("desktop", mode), "off")
            self.assertEqual(interface_config.effective_keyboard_mode("landscape", mode), mode)

    def test_screen_turned_back_like_landscape(self):
        self.assertEqual(display_rotation.rotation_for("desktop", "left"), "normal")

    def test_settings_page_greys_the_keyboard(self):
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage
        interface_config.save_layout("landscape")
        page = InterfaceSettingsPage()
        self.assertTrue(all(b.isEnabled() for b in page._keyboard_buttons.values()))
        page._set_layout("desktop")
        self.assertFalse(any(b.isEnabled() for b in page._keyboard_buttons.values()))
        self.assertIn("Desktop", page._keyboard_hint.text())
        page._set_layout("kiosk")
        self.assertTrue(all(b.isEnabled() for b in page._keyboard_buttons.values()))

    def test_viewport_buttons_icons_in_desktop(self):
        from cnc_ui.widgets import viewport3d
        from PySide6.QtWidgets import QPushButton
        btn = QPushButton("Orbit")
        viewport3d._icon_only(btn, "orbit.svg", "Orbit: tip")
        self.assertEqual(btn.text(), "")
        self.assertFalse(btn.icon().isNull())
        self.assertEqual((btn.width(), btn.height()), viewport3d.ICON_BUTTON_SIZE)
        self.assertIn("Orbit", btn.toolTip())


if __name__ == "__main__":
    unittest.main()

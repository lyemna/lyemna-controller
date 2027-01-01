# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Program page header (text size beside the buttons), the tab bar's line
search, Settings > Interface > I have a keyboard, and the Shutdown
button's height."""

import os
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import gcode_editor_config as cfg  # noqa: E402
from cnc_ui import interface_config  # noqa: E402

_PROGRAM = "\n".join(["G54", "G21", "G0 Z10", "S18000 M3", "G1 X10 F500", "G1 Y10", "M5", "M2"])


class _App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])


class SearchTest(_App):
    def setUp(self):
        from cnc_ui.widgets.gcode_editor import GcodeEditor
        self.editor = GcodeEditor(read_only=True)
        self.editor.setPlainText(_PROGRAM)

    def line(self):
        return self.editor.textCursor().blockNumber() + 1

    def test_line_number(self):
        self.assertTrue(self.editor.search("5"))
        self.assertEqual(self.line(), 5)
        self.assertTrue(self.editor.search(" 1 "))
        self.assertEqual(self.line(), 1)

    def test_out_of_range_and_empty(self):
        self.editor.search("3")
        for query in ("0", "99", "", "   ", None):
            self.assertFalse(self.editor.search(query), query)
        self.assertEqual(self.line(), 3)  # the cursor stays put

    def test_text_finds_next_and_wraps(self):
        self.assertTrue(self.editor.search("g1"))      # any case
        self.assertEqual(self.line(), 5)
        self.assertTrue(self.editor.search("G1"))
        self.assertEqual(self.line(), 6)
        self.assertTrue(self.editor.search("G1"))      # wraps to the first
        self.assertEqual(self.line(), 5)
        self.assertFalse(self.editor.search("G38"))

    def test_query_is_capped(self):
        self.assertFalse(self.editor.search("G" * 10_000))


class ProgramHeaderTest(_App):
    def setUp(self):
        saved = {}
        for name, fake in (("load_zoom", lambda view: saved.get(view, 100)),
                           ("save_zoom", lambda view, v: saved.__setitem__(view, v))):
            p = mock.patch.object(cfg, name, side_effect=fake)
            p.start()
            self.addCleanup(p.stop)
        from cnc_ui.widgets.stackside import StackSideWidget
        self.side = StackSideWidget()

    def test_zoom_sits_before_the_buttons(self):
        for bar, first_button in ((self.side.program_viewer_zoom, self.side.start_from_line_btn),
                                  (self.side.program_editor_zoom, None)):
            # The buttons' row: the tab's first row that is a layout (the
            # file name has its own row above it).
            tab = bar.parentWidget().layout()
            header = next(tab.itemAt(i).layout() for i in range(tab.count())
                          if tab.itemAt(i).layout() is not None)
            widgets = [header.itemAt(i).widget() for i in range(header.count())]
            self.assertIn(bar, widgets)
            if first_button is not None:
                self.assertLess(widgets.index(bar), widgets.index(first_button))
            # Slider and value only: no - / + buttons.
            from PySide6.QtWidgets import QPushButton
            self.assertEqual(bar.findChildren(QPushButton), [])

    def test_search_in_the_tab_bar(self):
        from PySide6.QtCore import Qt
        self.assertIsNotNone(self.side.program_tabs.cornerWidget(Qt.TopRightCorner))
        self.side.program_viewer.setPlainText(_PROGRAM)
        self.side.program_tabs.setCurrentIndex(0)
        self.side.program_search.setText("4")
        self.side._search_program()
        self.assertEqual(self.side.program_viewer.textCursor().blockNumber(), 3)
        self.side.program_editor.setPlainText(_PROGRAM)
        self.side.program_tabs.setCurrentIndex(1)
        self.side.program_search.setText("M5")
        self.side._search_program()
        self.assertEqual(self.side.program_editor.textCursor().blockNumber(), 6)


class KeyboardModeTest(_App):
    def setUp(self):
        # A throwaway settings file, not the user's: its own app name.
        for name in ("ORG", "APP"):
            p = mock.patch.object(interface_config, name, f"LyemnaTest{name}")
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._remove_settings_file)
        QSettings(interface_config.ORG, interface_config.APP).clear()

    def _remove_settings_file(self):
        path = Path(QSettings(interface_config.ORG, interface_config.APP).fileName())
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass

    def test_default_off_and_round_trip(self):
        self.assertEqual(interface_config.load_keyboard_mode(), "off")
        for mode in ("typing", "off", "shown"):
            interface_config.save_keyboard_mode(mode)
            self.assertEqual(interface_config.load_keyboard_mode(), mode)
        with self.assertRaises(ValueError):
            interface_config.save_keyboard_mode("hidden")

    def test_old_i_have_a_keyboard_becomes_off(self):
        settings = QSettings(interface_config.ORG, interface_config.APP)
        settings.setValue("interface/has_keyboard", "true")
        settings.sync()
        self.assertEqual(interface_config.load_keyboard_mode(), "off")
        settings.setValue("interface/keyboard_mode", "bogus")
        settings.sync()
        self.assertEqual(interface_config.load_keyboard_mode(), "off")

    def test_pages_width_clamped(self):
        # The default is the start width, just over the minimum.
        self.assertEqual(interface_config.load_pages_width(), interface_config.PAGES_WIDTH_START)
        self.assertGreaterEqual(interface_config.PAGES_WIDTH_START, interface_config.PAGES_WIDTH_MIN)
        self.assertEqual(interface_config.load_pages_width("Design"), interface_config.DESIGN_PAGES_WIDTH_MIN)
        interface_config.save_pages_width(10)
        self.assertEqual(interface_config.load_pages_width(), interface_config.PAGES_WIDTH_MIN)
        self.assertEqual(interface_config.clamp_pages_width("nan?"), interface_config.PAGES_WIDTH_MIN)
        # Every page but Design shares the one width.
        interface_config.save_pages_width(900, "ncCam")
        self.assertEqual(interface_config.load_pages_width("ATC"), 900)


    def test_page_saves_and_signals(self):
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage
        page = InterfaceSettingsPage()
        seen = []
        page.keyboardModeChanged.connect(seen.append)
        page._keyboard_buttons["typing"].click()
        self.assertEqual(interface_config.load_keyboard_mode(), "off")  # only at Save
        with mock.patch.object(interface_config, "apply_to_app"):
            page.save()
        self.assertEqual(seen, ["typing"])
        self.assertEqual(interface_config.load_keyboard_mode(), "typing")
        page._keyboard_buttons["off"].click()
        page.revert()
        self.assertTrue(page._keyboard_buttons["typing"].isChecked())


class ShutdownHeightTest(_App):
    def test_matches_dust_air(self):
        from PySide6.QtWidgets import QToolButton

        from cnc_ui.widgets.main_action_button import MainActionButton
        from cnc_ui.widgets.sidebar import SideBarWidget
        bar = SideBarWidget()
        shutdown = next(b for b in bar.findChildren(QToolButton) if b.text() == "Shutdown")
        dust = MainActionButton("Dust air", "dust_air.svg")
        self.assertEqual(shutdown.minimumHeight(), dust.height())
        self.assertEqual(shutdown.maximumHeight(), dust.height())


if __name__ == "__main__":
    unittest.main()

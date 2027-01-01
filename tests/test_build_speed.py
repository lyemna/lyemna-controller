# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""What keeps the UI build fast (docs/dev/screen-layout.md, "Building the
UI fast"): pages made inside their scroll areas, and no Python filter on
the application for the spin boxes."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.modules.setdefault("linuxcnc", None)
sys.modules.setdefault("hal", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QLabel, QStackedWidget, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

from cnc_ui import interface_config  # noqa: E402
from cnc_ui.widgets.stackside import VerticalScrollArea  # noqa: E402


def _areas_in(stack):
    return [child for child in stack.findChildren(VerticalScrollArea)
            if child.parentWidget() is stack]


class BuildInPlaceTest(unittest.TestCase):
    def test_around_builds_the_page_in_the_area(self):
        stack = QStackedWidget()
        made = []

        def make(holder):
            made.append(holder)
            return QLabel("page", holder)

        area, page = VerticalScrollArea.around(make, stack)
        self.assertIs(made[0], area.viewport())
        self.assertIs(area.widget(), page)
        self.assertIs(page.parentWidget(), area.viewport())
        self.assertIs(area.parentWidget(), stack)

    def test_settings_pages_all_in_the_stack(self):
        # A page built in its area but left out of the list would leave the
        # area loose on the stack, drawn over the current page.
        from cnc_ui.widgets.settings_dialog import SettingsDialog
        holder = QWidget()
        dialog = SettingsDialog(holder)
        areas = _areas_in(dialog._stack)
        self.assertTrue(areas)
        for area in areas:
            self.assertGreaterEqual(dialog._stack.indexOf(area), 0)
        self.assertEqual(dialog._areas, {})
        holder.deleteLater()

    def test_section_pages_all_in_the_stack(self):
        from cnc_ui.widgets.stackside import StackSideWidget
        side = StackSideWidget()
        areas = _areas_in(side._stack)
        self.assertEqual(len(areas), len(side.section_names))
        for area in areas:
            self.assertGreaterEqual(side._stack.indexOf(area), 0)
            self.assertIs(area.widget().parentWidget(), area.viewport())
        side.deleteLater()


class SpinButtonsStyleTest(unittest.TestCase):
    def test_a_style_not_an_app_filter(self):
        interface_config.hide_spin_buttons(app)
        self.assertIs(app.style(), app._lyemna_no_spin_buttons)
        self.assertIsInstance(app.style(), interface_config._NoSpinButtonsStyle)


if __name__ == "__main__":
    unittest.main()

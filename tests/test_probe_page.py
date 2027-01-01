# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Probe page: it fits the narrowest pages column (run: python -m
unittest discover tests)."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

from cnc_ui.interface_config import PAGES_WIDTH_MIN as _PAGES_MIN_WIDTH  # noqa: E402

_APP = QApplication.instance() or QApplication([])


class ProbePageWidthTest(unittest.TestCase):
    def test_every_tab_fits_the_narrowest_column(self):
        from cnc_ui.widgets.probe_page import ProbePage  # noqa: PLC0415

        page = ProbePage()
        self.addCleanup(page.deleteLater)
        page._tool_label.setText("Probe T99: not loaded")
        page._input_label.setText("Input: TRIGGERED")
        tabs = page.findChild(QTabWidget)
        for index in range(tabs.count()):
            with self.subTest(tab=tabs.tabText(index)):
                self.assertLessEqual(tabs.widget(index).minimumSizeHint().width(), _PAGES_MIN_WIDTH)
        self.assertLessEqual(page.minimumSizeHint().width(), _PAGES_MIN_WIDTH)

    def test_routine_buttons_stay_touch_sized(self):
        from cnc_ui.widgets.probe_page import ProbePage  # noqa: PLC0415

        page = ProbePage()
        self.addCleanup(page.deleteLater)
        buttons = list(page._op_buttons.values())
        self.assertTrue(buttons)
        for button in buttons:
            self.assertGreaterEqual(button.minimumHeight(), 60)
            self.assertGreaterEqual(button.minimumWidth(), 90)


if __name__ == "__main__":
    unittest.main()

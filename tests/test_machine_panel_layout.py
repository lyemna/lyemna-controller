# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Machine page's arrangement per screen layout (run: python -m unittest discover tests)."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui.widgets.machine_panel import MachinePanel  # noqa: E402

_APP = QApplication.instance() or QApplication([])

# The kiosk page's width: a 1080 px screen less the window and column
# margins and a scrollbar.
_KIOSK_PAGE_WIDTH = 1050


class KioskMachinePanelTest(unittest.TestCase):
    def setUp(self):
        self.panel = MachinePanel(kiosk=True)

    def tearDown(self):
        self.panel.deleteLater()

    def test_dro_beside_the_jog_frame(self):
        row = self.panel._jogging_layout
        self.assertEqual(row.indexOf(self.panel.position_dro), 0)
        self.assertEqual(row.indexOf(self.panel.jog_frame), 1)

    def test_fits_a_portrait_screen_and_is_shorter(self):
        landscape = MachinePanel()
        try:
            self.assertLessEqual(self.panel.minimumSizeHint().width(), _KIOSK_PAGE_WIDTH)
            self.assertLess(self.panel.sizeHint().height(), landscape.sizeHint().height() - 100)
        finally:
            landscape.deleteLater()

    def test_zones_borrow_and_return_the_jog_frame(self):
        frame = self.panel.lend_jog_frame()
        self.assertEqual(self.panel._jogging_layout.indexOf(frame), -1)
        self.panel.restore_jog_frame()
        self.assertEqual(self.panel._jogging_layout.indexOf(frame), 1)


class LandscapeMachinePanelTest(unittest.TestCase):
    def test_dro_above_the_jog_frame(self):
        panel = MachinePanel()
        try:
            self.assertEqual(panel._jogging_layout.indexOf(panel.position_dro), -1)
            self.assertEqual(panel._jogging_layout.indexOf(panel.jog_frame), 0)
        finally:
            panel.deleteLater()


if __name__ == "__main__":
    unittest.main()

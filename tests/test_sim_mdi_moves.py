# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The in-process simulation moves for plain MDI moves (macros, typed MDI):
LinuxCNCBridge._simulate_move."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from cnc_ui.linuxcnc_bridge import LinuxCNCBridge


class SimMoveTest(unittest.TestCase):
    def setUp(self):
        QApplication.instance() or QApplication([])
        self.bridge = LinuxCNCBridge()
        self.bridge._simulated = True
        self.bridge._sim_position = [0.0, 0.0, 0.0]

    def test_absolute_lowercase(self):
        self.bridge.mdi("G0 x100")
        self.assertEqual(self.bridge._sim_position, [100.0, 0.0, 0.0])

    def test_incremental_is_remembered(self):
        for line in ("G91", "G0 X20", "G1 Y-5 F300", "G0 X-20", "G90", "G0 Z3"):
            self.bridge.mdi(line)
        self.assertEqual(self.bridge._sim_position, [0.0, -5.0, 3.0])
        self.assertEqual(self.bridge._sim_feed, 300.0)

    def test_g53_is_machine_coordinates(self):
        offset = self.bridge._sim_workspace_offsets[self.bridge._sim_workspace]
        self.bridge.mdi("G53 G0 Z0")
        self.assertAlmostEqual(self.bridge._sim_position[2], -offset[2])

    def test_not_plain_moves_ignored(self):
        for line in ("G4 P1", "G28", "G92 X0", "o<x> call", "G0 X[1+1]", "(G0 X50)"):
            self.bridge.mdi(line)
        self.assertEqual(self.bridge._sim_position, [0.0, 0.0, 0.0])


if __name__ == "__main__":
    unittest.main()

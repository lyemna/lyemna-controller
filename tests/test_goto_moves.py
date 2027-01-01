# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Go Home / Go XYZ0 / G30 (linuxcnc_bridge.py): the MDI lines move Z
first, are checked as one path, and the simulation follows them."""

import unittest

from PySide6.QtCore import QCoreApplication

from cnc_ui.linuxcnc_bridge import LinuxCNCBridge


class _RecordingBridge(LinuxCNCBridge):
    """Simulated, without launch() (which would start LinuxCNC on the Pi),
    and recording the lines mdi_lines() was asked to send."""

    def __init__(self):
        super().__init__(spawn=False)
        self._simulated = True
        self._home_position = {"X": 0.0, "Y": 0.0, "Z": -10.0}
        self.sent = []

    def mdi_lines(self, lines, sim_moves=()):
        self.sent.append(list(lines))
        return super().mdi_lines(lines, sim_moves)


class GotoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.bridge = _RecordingBridge()
        self.offset = self.bridge._sim_workspace_offsets[self.bridge._sim_workspace]

    def machine(self):
        return tuple(self.bridge._sim_position[i] + self.offset[i] for i in range(3))

    def test_home_moves_z_first(self):
        self.bridge._sim_position = [50.0, -80.0, -120.0]
        self.assertTrue(self.bridge.go_to_home_position())
        lines = self.bridge.sent[-1]
        self.assertEqual(lines, ["G90 G53 G0 Z-10.0000", "G90 G53 G0 X0.0000 Y0.0000"])
        self.assertEqual(self.machine(), (0.0, 0.0, -10.0))

    def test_work_zero_lifts_travels_then_goes_down(self):
        workspace = self.bridge._active_workspace()
        # Spindle below the home Z: lift first.
        self.bridge._sim_position = [50.0, -80.0, -120.0 - self.offset[2]]
        self.bridge.go_to_work_zero()
        self.assertEqual(self.bridge.sent[-1], [
            "G90 G53 G0 Z-10.0000", f"G90 {workspace} G0 X0 Y0", f"G90 {workspace} G0 Z0",
        ])
        self.assertEqual(self.bridge._sim_position, [0.0, 0.0, 0.0])
        # Already above the home Z: no lift (never down before travelling).
        self.bridge._sim_position = [50.0, -80.0, 5.0 - self.offset[2]]
        self.bridge.go_to_work_zero()
        self.assertEqual(self.bridge.sent[-1][0], f"G90 {workspace} G0 X0 Y0")

    def test_g30_set_and_go(self):
        self.bridge._sim_position = [10.0, -20.0, -30.0]
        stored = self.machine()
        self.assertTrue(self.bridge.set_g30_position())
        self.bridge._sim_position = [0.0, 0.0, 0.0]
        self.bridge.go_to_g30()
        self.assertEqual(self.bridge.sent[-1], ["G90 G53 G0 Z#5183", "G90 G30"])
        self.assertEqual(self.machine(), stored)

    def test_refused_lines_send_nothing(self):
        refused = []
        self.bridge.mdiRefused.connect(refused.append)
        self.bridge.set_mdi_check(lambda line: None, lambda lines: "in a zone")
        self.bridge._sim_position = [50.0, -80.0, -120.0]
        before = list(self.bridge._sim_position)
        self.assertFalse(self.bridge.go_to_home_position())
        self.assertEqual(refused, ["in a zone"])
        self.assertEqual(self.bridge._sim_position, before)

    def test_bad_home_value_refused(self):
        self.bridge._home_position = {"X": float("nan"), "Y": 0.0, "Z": 0.0}
        errors = []
        self.bridge.errorReceived.connect(errors.append)
        self.assertFalse(self.bridge.go_to_home_position())
        self.assertEqual(self.bridge.sent, [])
        self.assertEqual(len(errors), 1)


if __name__ == "__main__":
    unittest.main()

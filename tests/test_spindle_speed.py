# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Spindle RPM while a program runs: S follows the executing line, actual
rpm falls back to the commanded speed on an open-loop spindle, and the set
box follows the program's S."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from cnc_ui.linuxcnc_bridge import actual_spindle_rpm, commanded_spindle_speed


class CommandedSpeedTest(unittest.TestCase):
    def test_running_uses_motion_not_readahead(self):
        # Interpreter already read S6000 further down; motion still runs S18000.
        self.assertEqual(commanded_spindle_speed(18000.0, 6000.0, True), 18000.0)

    def test_reverse_is_positive(self):
        self.assertEqual(commanded_spindle_speed(-12000.0, 12000.0, True), 12000.0)

    def test_off_shows_modal_s(self):
        self.assertEqual(commanded_spindle_speed(0.0, 18000.0, False), 18000.0)
        self.assertEqual(commanded_spindle_speed(18000.0, 9000.0, False), 9000.0)

    def test_bad_values(self):
        self.assertEqual(commanded_spindle_speed(None, None, True), 0.0)
        self.assertEqual(commanded_spindle_speed("x", float("nan"), False), 0.0)


class ActualRpmTest(unittest.TestCase):
    def test_feedback_wired(self):
        self.assertEqual(actual_spindle_rpm(-300.0, True, 20000.0, True), 18000.0)

    def test_open_loop_uses_commanded(self):
        # speed-in unwired reads 0: show what the drive is told instead.
        self.assertEqual(actual_spindle_rpm(0.0, False, 18000.0, True), 18000.0)
        self.assertEqual(actual_spindle_rpm(0.0, False, -9000.0, True), 9000.0)

    def test_open_loop_off_is_zero(self):
        self.assertEqual(actual_spindle_rpm(0.0, False, 18000.0, False), 0.0)

    def test_unknown(self):
        self.assertEqual(actual_spindle_rpm(None, False, None, True), -1.0)


class SetBoxFollowsProgramTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from cnc_ui.widgets.fixedside import FixedSideWidget
        self.panel = FixedSideWidget()
        self.box = self.panel._spindle_rpm_input
        self.box.setValue(1000)
        self.sent = []
        self.box.editingFinished.connect(lambda: self.sent.append(self.box.value()))

    def tearDown(self):
        self.panel.deleteLater()

    def test_follows_while_running(self):
        self.panel._on_speed_changed(18000.0, 1.0, True)
        self.assertEqual(self.box.value(), 18000)
        self.assertEqual(self.panel._speed_value_label.text(), "S 18000")
        self.assertEqual(self.sent, [])  # never echoes an M3 back

    def test_keeps_typed_value_while_off(self):
        self.panel._on_speed_changed(18000.0, 1.0, False)
        self.assertEqual(self.box.value(), 1000)


class FeedSpeedWidthTest(unittest.TestCase):
    """Feed / Speed grows up to TFS_MAX_WIDTH, then the three sections
    stay together in the middle of the panel."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtCore import Qt
        from cnc_ui.widgets.fixedside import FixedSideWidget
        # This class runs first (alphabetical): the application may not
        # exist yet. One panel, resized per test.
        cls.app = QApplication.instance() or QApplication([])
        cls.panel = FixedSideWidget()
        cls.panel.setAttribute(Qt.WA_DontShowOnScreen)
        cls.panel.show()

    def _at(self, width):
        self.panel.setFixedWidth(width)
        self.panel.layout().activate()
        return self.panel._tfs_section

    def test_wide_panel_capped_and_centred(self):
        tfs = self._at(1600)
        self.assertEqual(tfs.width(), self.panel.TFS_MAX_WIDTH)
        self.assertLess(abs(tfs.geometry().center().x() - 800), 10)

    def test_narrow_panel_takes_what_is_left(self):
        tfs = self._at(900)
        self.assertLess(tfs.width(), self.panel.TFS_MAX_WIDTH)
        self.assertGreater(tfs.width(), 300)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""hal_hints (no Qt) and the tooltip filter: each controller button's halui
pin / G-code, shown under its tooltip while HAL commands is on."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cnc_ui import hal_catalog, hal_hints  # noqa: E402


class HintTest(unittest.TestCase):
    def test_hints(self):
        self.assertIn("halui: halui.program.run", hal_hints.hint("play"))
        self.assertIn("halui.axis.x.plus", hal_hints.hint("jog_plus", "X"))
        self.assertIn("G10 L20 P0 Z0", hal_hints.hint("zero", "z"))
        self.assertIn("M3", hal_hints.hint("spindle_fwd"))
        # Lines that need an axis are left out without one.
        self.assertEqual(hal_hints.hint("zero"), "")
        self.assertEqual(hal_hints.hint("nope"), "")
        with self.assertRaises(ValueError):
            hal_hints.hint("zero", "X; rm")
        self.assertEqual(hal_hints.with_hint("Play", "play").splitlines()[0], "Play")
        self.assertEqual(hal_hints.with_hint("Plain", "nope"), "Plain")

    def test_ui_pins_are_halui_inputs(self):
        # Every pin a graph can press a UI button with is a halui bit input.
        for pin in hal_hints.UI_PINS:
            self.assertEqual(hal_catalog.system_pin(pin), ("bit", "in"), pin)


class FilterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_tag_and_filter(self):
        from PySide6.QtCore import QEvent, QPoint
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QLabel, QPushButton
        from cnc_ui.widgets import hal_hint_filter as hf

        button = QPushButton("Play")
        button.setToolTip("Play the program")
        hf.tag(button, "play")
        caption = QLabel("Play", button)            # a child label stands for its button
        with self.assertRaises(ValueError):
            hf.tag(button, "nope")
        self.assertTrue(hf.hint_for(button).startswith("Play the program\n\nhalui: halui.program.run"))
        self.assertIsNone(hf.hint_for(QPushButton()))
        on = [False]
        filt = hf.HalHintFilter(enabled=lambda: on[0])
        event = QHelpEvent(QEvent.ToolTip, QPoint(1, 1), QPoint(1, 1))
        self.assertFalse(filt.eventFilter(caption, event))          # off: Qt's own tooltip
        on[0] = True
        self.assertTrue(filt.eventFilter(caption, event))
        self.assertFalse(filt.eventFilter(QPushButton(), event))     # not tagged
        self.assertFalse(filt.eventFilter(button, QEvent(QEvent.Enter)))

    def test_filter_on_tagged_widgets_only(self):
        # Not on the application: every event of the app would go through it.
        from PySide6.QtCore import QEvent, QPoint
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QToolTip
        from cnc_ui.widgets import hal_hint_filter as hf

        shared = hf.shared_filter()
        self.assertIs(hf.shared_filter(), shared)
        old_enabled = shared._enabled
        shared._enabled = lambda: True
        try:
            button = hf.tag(QPushButton("Stop"), "stop")
            caption = QLabel("Stop", button)
            event = QHelpEvent(QEvent.ToolTip, QPoint(1, 1), QPoint(1, 1))
            # The caption's tooltip event goes up to the tagged button.
            QToolTip.hideText()
            QApplication.sendEvent(caption, event)
            self.assertIn("halui.program.stop", QToolTip.text())
            QToolTip.hideText()
            plain = QPushButton("Other")
            plain.setToolTip("Plain")
            QApplication.sendEvent(QLabel("x", plain), QHelpEvent(QEvent.ToolTip, QPoint(1, 1), QPoint(1, 1)))
            self.assertNotIn("halui", QToolTip.text())
        finally:
            shared._enabled = old_enabled


if __name__ == "__main__":
    unittest.main()

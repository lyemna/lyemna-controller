# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Shutdown / closing the window asks first (main_window._confirm_close)."""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import main_window as mw  # noqa: E402

_APP = QApplication.instance() or QApplication([])


def _window(idle=True):
    return SimpleNamespace(_closing=False, bridge=SimpleNamespace(interp_idle=idle))


class ConfirmCloseTest(unittest.TestCase):
    def test_cancel_keeps_the_controller_open(self):
        window = _window()
        with mock.patch.object(mw, "ask_confirm", return_value=False) as ask:
            self.assertFalse(mw.CncMainWindow._confirm_close(window))
        self.assertFalse(window._closing)
        self.assertTrue(ask.call_args.kwargs["destructive"])

    def test_confirm_closes_and_asks_once(self):
        window = _window()
        with mock.patch.object(mw, "ask_confirm", return_value=True) as ask:
            self.assertTrue(mw.CncMainWindow._confirm_close(window))
            # Qt's second close event while the window goes: no new question.
            self.assertTrue(mw.CncMainWindow._confirm_close(window))
        self.assertEqual(ask.call_count, 1)

    def test_running_program_is_named(self):
        window = _window(idle=False)
        with mock.patch.object(mw, "ask_confirm", return_value=False) as ask:
            mw.CncMainWindow._confirm_close(window)
        self.assertIn("program is running", ask.call_args.args[2])


if __name__ == "__main__":
    unittest.main()

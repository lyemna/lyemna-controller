# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Leaving the Tools page with unsaved tool table edits asks to save or
cancel them (ToolTablePage.confirm_leave, main_window._on_section_selected)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import main_window as mw  # noqa: E402
from cnc_ui.tool_table import ToolTable  # noqa: E402
from cnc_ui.widgets import tool_table_page as ttp  # noqa: E402

_APP = QApplication.instance() or QApplication([])


class _Bridge(QObject):
    toolChanged = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.reloads = 0

    def reload_tool_table(self):
        self.reloads += 1


class ConfirmLeaveTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "tool.tbl"
        self.path.write_text("T1 P1 D6 Z+0 ;6mm flat\n", encoding="utf-8")
        self.table = ToolTable()
        self.table.set_path(self.path)
        self.bridge = _Bridge()
        self.page = ttp.ToolTablePage()
        self.page.bind(self.bridge, self.table)

    def tearDown(self):
        self.page.deleteLater()
        self._tmp.cleanup()

    def _edit(self):
        self.page._add_tool(edit_name=False)
        self.assertTrue(self.page.has_unsaved_changes())

    def test_nothing_unsaved_leaves_without_asking(self):
        with mock.patch.object(ttp, "ask_choice") as ask:
            self.assertTrue(self.page.confirm_leave())
        ask.assert_not_called()

    def test_back_keeps_the_edits_and_the_page(self):
        self._edit()
        with mock.patch.object(ttp, "ask_choice", return_value=None) as ask:
            self.assertFalse(self.page.confirm_leave())
        self.assertIn("save the table or cancel", ask.call_args.args[2])
        self.assertTrue(self.page.has_unsaved_changes())
        self.assertEqual(len(self.table.tools()), 1)

    def test_save_writes_the_table(self):
        self._edit()
        with mock.patch.object(ttp, "ask_choice", return_value="Save"):
            self.assertTrue(self.page.confirm_leave())
        self.assertFalse(self.page.has_unsaved_changes())
        self.assertEqual(len(self.table.tools()), 2)
        self.assertEqual(self.bridge.reloads, 1)

    def test_cancel_drops_the_edits(self):
        self._edit()
        with mock.patch.object(ttp, "ask_choice", return_value="Cancel modifications"):
            self.assertTrue(self.page.confirm_leave())
        self.assertFalse(self.page.has_unsaved_changes())
        self.assertEqual(self.page._table.rowCount(), 1)
        self.assertEqual(len(self.table.tools()), 1)


class SectionChangeTest(unittest.TestCase):
    def _window(self, leave):
        page = SimpleNamespace(confirm_leave=mock.Mock(return_value=leave))
        return SimpleNamespace(
            _last_section="Tools",
            stackside=SimpleNamespace(tool_table_page=page, set_current_section=mock.Mock()),
            sidebar=SimpleNamespace(set_active_section=mock.Mock()),
        )

    def test_refused_leave_stays_on_tools(self):
        window = self._window(leave=False)
        mw.CncMainWindow._on_section_selected(window, "Machine")
        window.sidebar.set_active_section.assert_called_once_with("Tools")
        window.stackside.set_current_section.assert_not_called()
        self.assertEqual(window._last_section, "Tools")

    def test_settings_overlay_asks_too(self):
        window = self._window(leave=False)
        mw.CncMainWindow._on_section_selected(window, "Settings")
        window.stackside.tool_table_page.confirm_leave.assert_called_once()
        window.sidebar.set_active_section.assert_called_once_with("Tools")


if __name__ == "__main__":
    unittest.main()

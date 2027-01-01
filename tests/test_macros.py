# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Macros (Program page > Macros): checks, macros.json, the generated
subroutine files, the store and the page."""

import json
import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from cnc_ui import macros as mc
from cnc_ui.macro_store import MacroStore

SAMPLE = mc.Macro(9001, "Macro Sample", "Finds the hole center using probe",
                  "G91 G1 X100 F3000\nG91 G1 X-100 F3000\nG90")


class CheckTest(unittest.TestCase):
    def test_valid_macro(self):
        macro = mc.check_macro(SAMPLE)
        self.assertEqual(macro.label, "P9001")
        self.assertEqual(macro.call_line, "o<lyemna_macro_9001> call")

    def test_refused(self):
        bad = [
            mc.Macro(0, "x", "", "G0 X1"),
            mc.Macro(True, "x", "", "G0 X1"),
            mc.Macro(100000, "x", "", "G0 X1"),
            mc.Macro(1, "", "", "G0 X1"),
            mc.Macro(1, "x" * 41, "", "G0 X1"),
            mc.Macro(1, "bad\x00name", "", "G0 X1"),
            mc.Macro(1, "x", "", ""),
            mc.Macro(1, "x", "", "(only a comment)"),
            mc.Macro(1, "x", "", "G0 X1\nM2"),
            mc.Macro(1, "x", "", "G0M30"),
            mc.Macro(1, "x", "", "m60"),
            mc.Macro(1, "x", "", "o<other> sub\no<other> endsub"),
            mc.Macro(1, "x", "", "%"),
            mc.Macro(1, "x", "", "G0 X1 (é)"),
            mc.Macro(1, "x", "", "G0 X" + "1" * 300),
        ]
        for macro in bad:
            with self.assertRaises(ValueError, msg=repr(macro)):
                mc.check_macro(macro)

    def test_allowed_lookalikes(self):
        # M200-style numbers, comments and names mentioning M2 are fine.
        code = "M200\n(M2 is not here)\n#<m2x> = 1\no100 if [#1 GT 0]\nG0 X1\no100 endif\no<lyemna_macro_9002> call"
        self.assertTrue(mc.check_code(code))

    def test_next_id(self):
        self.assertEqual(mc.next_id([]), 9001)
        self.assertEqual(mc.next_id([SAMPLE]), 9002)


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_round_trip(self):
        path = self.dir / mc.SETTINGS_FILE
        mc.save(path, [SAMPLE])
        macros, problem = mc.load(path)
        self.assertIsNone(problem)
        self.assertEqual(macros, [SAMPLE])
        if os.name == "posix":
            self.assertFalse(path.stat().st_mode & stat.S_IWOTH)

    def test_bad_file_is_kept_aside(self):
        path = self.dir / mc.SETTINGS_FILE
        path.write_text(json.dumps({"macros": [{"id": 1, "name": "x", "code": "M30"}]}))
        macros, problem = mc.load(path)
        self.assertEqual(macros, [])
        self.assertIn("M30", problem)
        self.assertFalse(path.exists())
        self.assertTrue((self.dir / "macros.json.bad").exists())

    def test_duplicate_ids_refused(self):
        with self.assertRaises(ValueError):
            mc.save(self.dir / mc.SETTINGS_FILE, [SAMPLE, SAMPLE])

    def test_subroutine_file(self):
        mc.write_subroutines(self.dir, [SAMPLE])
        text = (self.dir / "lyemna_macro_9001.ngc").read_text()
        lines = text.splitlines()
        # The sub line first: its offset never changes (LinuxCNC caches it).
        self.assertEqual(lines[0], "o<lyemna_macro_9001> sub")
        self.assertIn("o<lyemna_macro_9001> endsub", lines)
        self.assertEqual(lines[-1], "M2")
        self.assertIn("G91 G1 X100 F3000", lines)

    def test_parentheses_in_name_dont_break_comments(self):
        macro = mc.Macro(5, "Park (rear)", "a (b)", "G0 X0")
        text = mc.subroutine_text(macro)
        self.assertIn("(Macro P5: Park [rear])", text)

    def test_stale_files_removed_others_kept(self):
        (self.dir / "lyemna_macro_42.ngc").write_text("old")
        (self.dir / "lyemna_m6.ngc").write_text("keep")
        (self.dir / "lyemna_macro_notes.ngc").write_text("keep")
        mc.write_subroutines(self.dir, [SAMPLE])
        names = sorted(p.name for p in self.dir.iterdir())
        self.assertEqual(names, ["lyemna_m6.ngc", "lyemna_macro_9001.ngc", "lyemna_macro_notes.ngc"])


class _FakeBridge(QObject):
    machineOnChanged = Signal(bool)
    homedChanged = Signal(bool, bool, bool)
    interpIdleChanged = Signal(bool)

    def __init__(self, folder):
        super().__init__()
        self.ini_path = Path(folder) / "lyemna_sim.ini"
        self.sent = []
        self.subroutine_path = "subroutines"

    def read_ini_value(self, section, key):
        return self.subroutine_path

    def mdi(self, line):
        self.sent.append(line)
        return True


class StoreTest(unittest.TestCase):
    def setUp(self):
        QApplication.instance() or QApplication([])
        self.dir = Path(tempfile.mkdtemp())
        self.bridge = _FakeBridge(self.dir)
        self.store = MacroStore()
        self.store.bind(self.bridge)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_save_writes_json_and_subroutine(self):
        self.store.save_macro(SAMPLE)
        self.assertTrue((self.dir / "macros.json").exists())
        self.assertTrue((self.dir / "subroutines" / "lyemna_macro_9001.ngc").exists())

    def test_renumber_and_delete(self):
        self.store.save_macro(SAMPLE)
        self.store.save_macro(mc.Macro(9005, "Moved", "", "G0 X0"), old_id=9001)
        self.assertEqual([m.id for m in self.store.macros], [9005])
        self.assertFalse((self.dir / "subroutines" / "lyemna_macro_9001.ngc").exists())
        self.store.save_macro(mc.Macro(9006, "Other", "", "G0 X0"))
        with self.assertRaises(ValueError):  # taking another macro's ID
            self.store.save_macro(mc.Macro(9006, "Moved", "", "G0 X0"), old_id=9005)
        self.store.delete_macro(9005)
        self.assertEqual([m.id for m in self.store.macros], [9006])
        self.assertFalse((self.dir / "subroutines" / "lyemna_macro_9005.ngc").exists())

    def test_run_needs_machine_ready(self):
        self.store.save_macro(SAMPLE)
        self.assertIsNotNone(self.store.run(9001))  # machine off
        self.bridge.machineOnChanged.emit(True)
        self.assertIsNotNone(self.store.run(9001))  # not homed
        self.bridge.homedChanged.emit(True, True, True)
        self.bridge.interpIdleChanged.emit(False)
        self.assertIsNotNone(self.store.run(9001))  # busy
        self.bridge.interpIdleChanged.emit(True)
        self.assertIsNone(self.store.run(9001))
        self.assertEqual(self.bridge.sent, ["o<lyemna_macro_9001> call"])

    def test_simulation_gets_the_lines(self):
        self.bridge.is_simulated = True
        self.store.save_macro(mc.Macro(9002, "Square", "", "(a square)\nG91\nG0 X20\n\nG90"))
        self.bridge.machineOnChanged.emit(True)
        self.bridge.homedChanged.emit(True, True, True)
        self.assertIsNone(self.store.run(9002))
        self.assertEqual(self.bridge.sent, ["G91", "G0 X20", "G90"])

    def test_subroutine_path_outside_config_refused(self):
        self.bridge.subroutine_path = "../../etc"
        store = MacroStore()
        store.bind(self.bridge)
        self.assertEqual(store._folder, self.dir / "subroutines")


class PageTest(unittest.TestCase):
    def setUp(self):
        QApplication.instance() or QApplication([])
        self.dir = Path(tempfile.mkdtemp())
        self.bridge = _FakeBridge(self.dir)
        self.store = MacroStore()
        self.store.bind(self.bridge)
        from cnc_ui.widgets.macros_page import MacrosPage
        self.page = MacrosPage()
        self.page.bind(self.store)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_new_save_and_list(self):
        page = self.page
        page.new_macro()
        self.assertEqual(page.current_id, 9001)
        self.assertEqual(page.id_label.text(), "P9001")
        page.name_edit.setText("Park")
        page.code_edit.setPlainText("G53 G0 Z0")
        self.assertTrue(page.save())
        self.assertEqual(len(page.shown_ids()), 1)
        page.search.setText("nothing like it")
        self.assertEqual(page.shown_ids(), [])
        page.search.setText("park")
        self.assertEqual(len(page.shown_ids()), 1)

    def test_ids_count_up_and_cant_be_edited(self):
        page = self.page
        page.new_macro()
        page.name_edit.setText("One")
        page.code_edit.setPlainText("G0 X0")
        page.save()
        page.new_macro()
        self.assertEqual(page.id_label.text(), "P9002")
        from PySide6.QtWidgets import QLabel
        self.assertIsInstance(page.id_label, QLabel)  # shown, not an input

    def test_bad_macro_not_saved(self):
        page = self.page
        page.new_macro()
        page.name_edit.setText("End")
        page.code_edit.setPlainText("M30")
        self.assertFalse(page.save())
        self.assertIn("Not saved", page.message.text())
        self.assertEqual(self.store.macros, [])

    def test_run_confirms_and_unsaved_refused(self):
        page = self.page
        self.store.save_macro(SAMPLE)
        self.bridge.machineOnChanged.emit(True)
        self.bridge.homedChanged.emit(True, True, True)
        page.open_macro(9001)
        page.code_edit.setPlainText("G0 X5")       # unsaved edit
        page._run_open()
        self.assertEqual(self.bridge.sent, [])
        page.code_edit.setPlainText(SAMPLE.code)
        page.save()
        with mock.patch("cnc_ui.widgets.macros_page.ask_confirm", return_value=False):
            page._run_open()
        self.assertEqual(self.bridge.sent, [])
        with mock.patch("cnc_ui.widgets.macros_page.ask_confirm", return_value=True):
            page._run_open()
        self.assertEqual(self.bridge.sent, ["o<lyemna_macro_9001> call"])


if __name__ == "__main__":
    unittest.main()

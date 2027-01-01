# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for cnc_ui.file_manager (run: python -m unittest discover tests)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cnc_ui import file_manager as fm  # noqa: E402


class _TempRoots(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name).resolve()
        self.nc = base / "nc_files"
        self.usb = base / "usb"
        self.nc.mkdir()
        self.usb.mkdir()

    def tearDown(self):
        self._tmp.cleanup()


class ValidateNameTest(unittest.TestCase):
    def test_accepts_and_trims(self):
        self.assertEqual(fm.validate_name("  part 1.ngc "), "part 1.ngc")

    def test_rejects_bad_names(self):
        for bad in ("", "   ", ".", "..", "a/b", "a\\b", "x:y", "what?", "a*b",
                    "tab\there", "dot.", "CON", "con.ngc", "LPT1", "a" * 256):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                fm.validate_name(bad)


class EnsureInsideTest(_TempRoots):
    def test_inside_and_outside(self):
        self.assertEqual(fm.ensure_inside(self.nc, self.nc / "a"), self.nc / "a")
        with self.assertRaises(PermissionError):
            fm.ensure_inside(self.nc, self.nc / ".." / "usb")

    @unittest.skipUnless(hasattr(os, "symlink"), "no symlinks")
    def test_symlink_escape_is_hidden_and_refused(self):
        link = self.nc / "escape"
        try:
            link.symlink_to(self.usb, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks not permitted here")
        self.assertEqual(fm.list_folder(self.nc, self.nc), [])
        with self.assertRaises(PermissionError):
            fm.create_file(self.nc, link, "x")


class OperationsTest(_TempRoots):
    def test_list_folders_first_and_gcode_only(self):
        (self.nc / "b.ngc").write_text("G0")
        (self.nc / "A.nc").write_text("G0")
        (self.nc / "notes.txt").write_text("x")
        (self.nc / ".hidden.ngc").write_text("x")
        (self.nc / "zdir").mkdir()
        names = [e.path.name for e in fm.list_folder(self.nc, self.nc)]
        self.assertEqual(names, ["zdir", "A.nc", "b.ngc"])
        all_names = [e.path.name for e in fm.list_folder(self.nc, self.nc, show_all=True)]
        self.assertIn("notes.txt", all_names)

    def test_create_folder_and_file(self):
        folder = fm.create_folder(self.nc, self.nc, "jobs")
        self.assertTrue(folder.is_dir())
        created = fm.create_file(self.nc, folder, "part")
        self.assertEqual(created.name, "part.ngc")
        self.assertEqual(fm.create_file(self.nc, folder, "p.tap").name, "p.tap")
        with self.assertRaises(FileExistsError):
            fm.create_file(self.nc, folder, "part.ngc")
        with self.assertRaises(FileExistsError):
            fm.create_folder(self.nc, self.nc, "jobs")

    def test_rename_keeps_extension(self):
        src = self.nc / "old.nc"
        src.write_text("G0")
        renamed = fm.rename(self.nc, src, "new")
        self.assertEqual(renamed.name, "new.nc")
        (self.nc / "other.nc").write_text("G0")
        with self.assertRaises(FileExistsError):
            fm.rename(self.nc, renamed, "other.nc")
        with self.assertRaises(ValueError):
            fm.rename(self.nc, renamed, "../escape.nc")
        with self.assertRaises(PermissionError):
            fm.rename(self.nc, self.nc, "x")

    def test_delete_file_folder_and_root_refused(self):
        f = self.nc / "a.ngc"
        f.write_text("G0")
        d = self.nc / "d"
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "x.ngc").write_text("G0")
        fm.delete(self.nc, f)
        fm.delete(self.nc, d)
        self.assertFalse(f.exists() or d.exists())
        with self.assertRaises(PermissionError):
            fm.delete(self.nc, self.nc)
        with self.assertRaises(PermissionError):
            fm.delete(self.nc, self.usb)

    def test_copy_between_roots(self):
        src = self.nc / "a.ngc"
        src.write_text("G0 X1")
        copied = fm.copy_into(self.nc, src, self.usb, self.usb)
        self.assertEqual(copied.read_text(), "G0 X1")
        with self.assertRaises(FileExistsError):
            fm.copy_into(self.nc, src, self.usb, self.usb)
        src.write_text("G0 X2")
        fm.copy_into(self.nc, src, self.usb, self.usb, overwrite=True)
        self.assertEqual(copied.read_text(), "G0 X2")

        folder = self.usb / "jobs"
        folder.mkdir()
        (folder / "j.nc").write_text("G1")
        back = fm.copy_into(self.usb, folder, self.nc, self.nc)
        self.assertEqual((back / "j.nc").read_text(), "G1")

    def test_copy_refuses_outside_paths_and_self(self):
        outside = self.usb.parent / "secret.ngc"
        outside.write_text("x")
        with self.assertRaises(PermissionError):
            fm.copy_into(self.nc, outside, self.usb, self.usb)
        d = self.nc / "d"
        d.mkdir()
        with self.assertRaises(ValueError):
            fm.copy_into(self.nc, d, self.nc, d)


class UsbTest(unittest.TestCase):
    def test_unescape_mount(self):
        self.assertEqual(fm._unescape_mount("/media/pi/MY\\040STICK"), "/media/pi/MY STICK")

    def test_eject_rejects_unexpected_device(self):
        drive = fm.UsbDrive("x", Path("/media/x"), "/dev/sda1; rm -rf /")
        if sys.platform.startswith("linux") or sys.platform == "win32":
            with self.assertRaises(RuntimeError):
                fm.eject_usb(drive)

    def test_find_usb_drives_returns_list(self):
        self.assertIsInstance(fm.find_usb_drives(), list)


if __name__ == "__main__":
    unittest.main()

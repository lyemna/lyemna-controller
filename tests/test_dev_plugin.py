# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""tools/dev_plugin.py: install a plugin from its source folder and keep its
data folder (the CAD kernel) outside plugins/, linked."""

import importlib.util
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui.plugins import installer  # noqa: E402

_spec = importlib.util.spec_from_file_location("dev_plugin", ROOT / "tools" / "dev_plugin.py")
dev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dev)


class DevPluginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.plugins = self.root / "plugins"
        self.plugins.mkdir()
        self.cache = self.root / "cache"

    def tearDown(self):
        self.tmp.cleanup()

    def test_zips_the_source_and_the_installer_takes_it(self):
        data = dev.zip_folder(dev.DEFAULT_SOURCE)
        names = zipfile.ZipFile(__import__("io").BytesIO(data)).namelist()
        self.assertIn("operator_page/plugin.json", names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith(".pyc")])
        manifest = installer.install_bytes(self.plugins, data, replace=True)
        self.assertEqual(manifest.id, "operator_page")
        installer.install_bytes(self.plugins, data, replace=True)     # again: replaces

    @unittest.skipIf(sys.platform == "win32", "symbolic links need privileges on Windows")
    def test_data_survives_uninstall(self):
        data = self.plugins / ".operator_page.data"
        (data / "venv").mkdir(parents=True)
        (data / "venv" / "marker").write_text("kernel")
        installer.install_bytes(self.plugins, dev.zip_folder(dev.DEFAULT_SOURCE))
        self.assertIn("moved", dev.keep_data(self.plugins, "operator_page", self.cache))
        self.assertTrue(data.is_symlink())
        self.assertEqual((data / "venv" / "marker").read_text(), "kernel")   # through the link
        self.assertIn("kept", dev.keep_data(self.plugins, "operator_page", self.cache))  # a second run
        installer.uninstall(self.plugins, "operator_page")
        self.assertEqual((self.cache / "operator_page.data" / "venv" / "marker").read_text(), "kernel")

    @unittest.skipIf(sys.platform == "win32", "symbolic links need privileges on Windows")
    def test_new_data_folder_is_made_in_the_cache(self):
        self.assertIn("will be kept", dev.keep_data(self.plugins, "operator_page", self.cache))
        self.assertTrue((self.plugins / ".operator_page.data").is_symlink())
        self.assertTrue((self.cache / "operator_page.data").is_dir())


if __name__ == "__main__":
    unittest.main()

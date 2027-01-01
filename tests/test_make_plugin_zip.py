# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""tools/make_plugin_zip.py: the page example (and every example) packaged
as a reproducible .zip that the app's installer takes."""

import importlib.util
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui.plugins import installer  # noqa: E402

_spec = importlib.util.spec_from_file_location("make_plugin_zip", ROOT / "tools" / "make_plugin_zip.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)


class MakePluginZipTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_page_example_packaged_and_installed(self):
        path, manifest, digest = tool.package(tool.DEFAULT_SOURCE, self.root / "out")
        self.assertEqual(manifest.id, "operator_page")
        self.assertEqual(path.name, f"operator_page-{manifest.version}.zip")
        names = zipfile.ZipFile(path).namelist()
        self.assertIn("operator_page/plugin.json", names)
        self.assertEqual(len(digest), 64)
        plugins = self.root / "plugins"
        plugins.mkdir()
        self.assertEqual(installer.install_bytes(plugins, path.read_bytes()).id, "operator_page")
        self.assertTrue((plugins / "operator_page" / "plugin.py").is_file())

    def test_reproducible(self):
        self.assertEqual(tool.zip_folder(tool.DEFAULT_SOURCE), tool.zip_folder(tool.DEFAULT_SOURCE))

    def test_skips_caches_and_hidden_files(self):
        folder = self.root / "page"
        (folder / "__pycache__").mkdir(parents=True)
        (folder / "__pycache__" / "plugin.cpython-312.pyc").write_bytes(b"x")
        (folder / ".git").mkdir()
        (folder / ".git" / "HEAD").write_text("ref")
        (folder / ".hidden").write_text("x")
        (folder / "plugin.py").write_text("from cnc_ui.plugins.api import Plugin\n")
        manifest = json.loads((tool.DEFAULT_SOURCE / "plugin.json").read_text(encoding="utf-8"))
        manifest.update(id="page", icon="", permissions=[])
        manifest.pop("icon")
        (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
        names = zipfile.ZipFile(io.BytesIO(tool.zip_folder(folder))).namelist()
        self.assertEqual(names, ["page/plugin.json", "page/plugin.py"])

    def test_refuses_what_the_installer_refuses(self):
        folder = self.root / "broken"
        folder.mkdir()
        with self.assertRaises(installer.InstallError):
            tool.package(folder, self.root / "out")               # no plugin.json
        (folder / "plugin.json").write_text('{"id": "broken"}', encoding="utf-8")
        with self.assertRaises(installer.InstallError):
            tool.package(folder, self.root / "out")               # not a valid manifest
        self.assertFalse(list((self.root / "out").glob("*.zip")) if (self.root / "out").exists() else [])

    def test_every_example_packages(self):
        out = self.root / "all"
        self.assertEqual(tool.main(["--all", "--out", str(out)]), 0)
        ids = {p.name.rsplit("-", 1)[0] for p in out.glob("*.zip")}
        self.assertIn("operator_page", ids)
        self.assertFalse(list(out.glob("*.tmp")))


if __name__ == "__main__":
    unittest.main()

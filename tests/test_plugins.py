# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for cnc_ui.plugins and the example Mist Button plugin
(run: python -m unittest discover tests)."""

import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Plugins made here open no Claude Code link (a running controller's socket).
os.environ["LYEMNA_DESIGN_LINK"] = "0"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from cnc_ui.plugins import (  # noqa: E402
    InstallError, ManifestError, PluginManager, PluginPermissionError, installer, parse_manifest,
)

EXAMPLE = ROOT / "examples" / "plugins" / "mist_button"
EXAMPLE_VERSION = json.loads((EXAMPLE / "plugin.json").read_text(encoding="utf-8"))["version"]
_APP = QApplication.instance() or QApplication([])


def _manifest(**changes):
    data = {"id": "demo_plugin", "name": "Demo", "version": "1.0.0", "api_version": 1}
    data.update(changes)
    return json.dumps(data)


def _zip(files, folder=""):
    """A zip of {name: text or bytes}, optionally inside `folder`/."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(folder + name, content)
    return buffer.getvalue()


def _example_zip(folder="mist_button/"):
    return _zip({p.name: p.read_bytes() for p in EXAMPLE.iterdir() if p.is_file()}, folder)


class FakeBridge(QObject):
    coolantChanged = Signal(bool, bool)
    machineOnChanged = Signal(bool)
    estopChanged = Signal(bool)
    positionChanged = Signal(float, float, float)

    def __init__(self):
        super().__init__()
        self.calls = []

    def set_mist(self, on):
        self.calls.append(("mist", on))

    def set_flood(self, on):
        self.calls.append(("flood", on))

    def mdi(self, line):
        self.calls.append(("mdi", line))

    def estop(self):
        self.calls.append(("estop",))


class MemoryState:
    def __init__(self):
        self.ids = set()

    def load(self):
        return set(self.ids)

    def save(self, ids):
        self.ids = set(ids)


class ManifestTest(unittest.TestCase):
    def test_valid(self):
        manifest = parse_manifest(_manifest(permissions=["coolant"], settings={"size": 3}))
        self.assertEqual((manifest.id, manifest.entry, manifest.permissions), ("demo_plugin", "plugin.py", ("coolant",)))
        self.assertEqual(parse_manifest((EXAMPLE / "plugin.json").read_bytes()).id, "mist_button")

    def test_license(self):
        self.assertEqual(parse_manifest(_manifest()).license, "")
        self.assertEqual(parse_manifest(_manifest(license=" MIT ")).license, "MIT")
        for bad in (_manifest(license=5), _manifest(license="x" * 81), _manifest(license="ab")):
            with self.subTest(bad=bad[-30:]), self.assertRaises(ManifestError):
                parse_manifest(bad)
        # Lyemna's plugins are free software, with the text beside them (a
        # plugin's .zip is given out on its own).
        for folder in sorted([*EXAMPLE.parent.iterdir(), *(ROOT / "builtin_plugins").iterdir()]):
            if (folder / "plugin.json").exists():
                with self.subTest(plugin=folder.name):
                    manifest = parse_manifest((folder / "plugin.json").read_bytes())
                    self.assertEqual(manifest.license, "GPL-2.0-or-later")
                    self.assertEqual((folder / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())

    def test_invalid(self):
        for bad in (
            "not json", "[]", _manifest(id="Bad-Id"), _manifest(id="ab"), _manifest(version="1.0"),
            _manifest(api_version=2), _manifest(api_version=True), _manifest(entry="../x.py"),
            _manifest(entry="sub/plugin.py"), _manifest(permissions=["root"]),
            _manifest(permissions="coolant"), _manifest(extra=1), _manifest(name=""),
            _manifest(settings={"Bad Key": 1}), _manifest(settings={"x": [1]}),
            _manifest(icon="../icon.svg"), _manifest(icon="/etc/icon.png"),
            _manifest(icon="icon.exe"), _manifest(icon=5),
            json.dumps({"id": "demo_plugin"}),
        ):
            with self.subTest(bad=bad[:60]), self.assertRaises(ManifestError):
                parse_manifest(bad)


class InstallerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name) / "plugins"

    def tearDown(self):
        self._tmp.cleanup()

    def test_install_nested_and_flat(self):
        manifest = installer.install_bytes(self.dir, _example_zip())
        self.assertEqual(manifest.id, "mist_button")
        self.assertTrue((self.dir / "mist_button" / "plugin.py").is_file())
        with self.assertRaises(FileExistsError):
            installer.install_bytes(self.dir, _example_zip(folder=""))
        installer.install_bytes(self.dir, _example_zip(folder=""), replace=True)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["mist_button"])  # no temp left
        installer.uninstall(self.dir, "mist_button")
        self.assertFalse((self.dir / "mist_button").exists())

    def test_version_and_date_for_the_install_list(self):
        self.dir.mkdir(parents=True)
        path = self.dir / "mist_button.zip"
        path.write_bytes(_example_zip())
        self.assertEqual(installer.zip_version(path), EXAMPLE_VERSION)
        import os
        import time
        stamp = time.mktime((2026, 11, 22, 9, 5, 0, 0, 0, -1))
        os.utime(path, (stamp, stamp))
        self.assertEqual(installer.file_date(path), "2026-11-22 09:05")
        bad = self.dir / "bad.zip"
        bad.write_bytes(b"hello")
        with self.assertRaises(installer.InstallError):
            installer.zip_version(bad)

    def test_install_list_shows_version_and_date_columns(self):
        from PySide6.QtWidgets import QApplication, QTreeWidget
        from cnc_ui.widgets.file_browser_dialog import FileBrowserDialog
        _app = QApplication.instance() or QApplication([])
        self.dir.mkdir(parents=True)
        (self.dir / "mist_button.zip").write_bytes(_example_zip())
        (self.dir / "bad.zip").write_bytes(b"hello")
        dialog = FileBrowserDialog(None, self.dir, title="Install Plugin", extensions=(".zip",),
                                   confirm="Install", copy_from_usb=False, root_label="Plugins",
                                   root_folders=False,
                                   details=(("Version", installer.zip_version), ("Date", installer.file_date)))
        tree = dialog._nc_pane.findChild(QTreeWidget)
        header = [tree.headerItem().text(i) for i in range(tree.columnCount())]
        self.assertEqual(header, ["Name", "Version", "Date", "Size"])
        rows = {tree.topLevelItem(i).text(0): tree.topLevelItem(i) for i in range(tree.topLevelItemCount())}
        self.assertEqual(rows["mist_button.zip"].text(1), EXAMPLE_VERSION)
        self.assertRegex(rows["mist_button.zip"].text(2), r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertEqual(rows["bad.zip"].text(1), "?")           # unreadable: the row still shows
        dialog.deleteLater()

    def test_refuses_unsafe_zips(self):
        good = {"plugin.json": _manifest(), "plugin.py": "def create_plugin(c): return object()"}
        cases = {
            "zip slip": _zip({**good, "../evil.py": "x"}),
            "absolute": _zip({**good, "/etc/evil": "x"}),
            "backslash": _zip({**good, "..\\evil.py": "x"}),
            "no manifest": _zip({"plugin.py": "x"}),
            "no entry": _zip({"plugin.json": _manifest()}),
            "bad manifest": _zip({"plugin.json": _manifest(api_version=9), "plugin.py": "x"}),
            "no icon": _zip({"plugin.json": _manifest(icon="icons/tab.svg"), "plugin.py": "x"}),
            "not a zip": b"hello",
        }
        link = io.BytesIO()
        with zipfile.ZipFile(link, "w") as archive:
            for name, content in good.items():
                archive.writestr(name, content)
            info = zipfile.ZipInfo("link")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "/etc/passwd")
        cases["symlink"] = link.getvalue()
        for name, data in cases.items():
            with self.subTest(case=name), self.assertRaises(InstallError):
                installer.install_bytes(self.dir, data)
        self.assertFalse(any(self.dir.glob("*")) if self.dir.exists() else False)

    def test_size_limit(self):
        old = installer.MAX_UNPACKED_BYTES
        installer.MAX_UNPACKED_BYTES = 100
        try:
            data = _zip({"plugin.json": _manifest(), "plugin.py": "#" * 500})
            with self.assertRaises(InstallError):
                installer.install_bytes(self.dir, data)
        finally:
            installer.MAX_UNPACKED_BYTES = old

    def test_repository(self):
        repo = Path(self._tmp.name) / "repo"
        repo.mkdir()
        data = _example_zip()
        (repo / "mist_button.zip").write_bytes(data)
        index = {"plugins": [{
            "id": "mist_button", "name": "Mist Button", "version": "1.0.0",
            "description": "demo", "url": "mist_button.zip",
            "sha256": hashlib.sha256(data).hexdigest(),
        }]}
        (repo / "index.json").write_text(json.dumps(index), encoding="utf-8")
        entries = installer.fetch_index((repo / "index.json").as_uri())
        self.assertEqual([e.id for e in entries], ["mist_button"])
        self.assertEqual(installer.download_entry(entries[0]), data)

        (repo / "mist_button.zip").write_bytes(data + b"tampered")
        with self.assertRaises(InstallError):  # hash no longer matches
            installer.download_entry(entries[0])
        for url in ("http://example.com/index.json", "ftp://x/index.json", "index.json"):
            with self.subTest(url=url), self.assertRaises(InstallError):
                installer.check_url(url)


class ManagerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name) / "plugins"
        self.bridge = FakeBridge()
        self.state = MemoryState()
        self.manager = PluginManager(self.bridge, self.dir, self.state)
        self.problems = []
        self.manager.problem.connect(self.problems.append)

    def tearDown(self):
        self.manager.shutdown()
        self._tmp.cleanup()

    def _install(self, files):
        return self.manager.install_bytes(_zip(files))

    def test_a_built_in_plugin(self):
        app = Path(self._tmp.name) / "app"
        builtin = app / "builtin_plugins"
        installer.install_bytes(builtin, _example_zip())
        self.manager.install_bytes(_example_zip())          # an old installed copy
        manager = PluginManager(self.bridge, self.dir, self.state, builtin_dir=builtin)
        self.addCleanup(manager.shutdown)
        (only,) = manager.installed()                       # listed once: the app's
        self.assertTrue(only.builtin)
        self.assertEqual(only.folder, builtin / "mist_button")
        self.assertTrue(manager.is_enabled("mist_button"))
        manager.start()
        self.assertTrue(manager.is_running("mist_button"))  # without being enabled
        self.assertEqual(self.state.ids, set())
        self.assertEqual(manager._data_folder(only), app / "plugins" / ".mist_button.data")
        # Neither switched off, removed nor replaced.
        self.assertFalse(manager.set_enabled("mist_button", False))
        self.assertTrue(manager.is_running("mist_button"))
        with self.assertRaises(installer.InstallError):
            manager.uninstall("mist_button")
        with self.assertRaises(installer.InstallError):
            manager.install_bytes(_example_zip(), replace=True)

    def test_built_in_ones_are_not_listed_in_settings(self):
        from PySide6.QtWidgets import QLabel
        from cnc_ui.widgets.plugins_settings_page import PluginsSettingsPage
        builtin = Path(self._tmp.name) / "app" / "builtin_plugins"
        installer.install_bytes(builtin, _example_zip())
        page = PluginsSettingsPage()

        def shown():
            return " ".join(label.text() for label in page.findChildren(QLabel) if not label.isHidden()
                            and label.parentWidget().objectName() == "pluginRow")
        page.bind(PluginManager(self.bridge, self.dir, self.state, builtin_dir=builtin))
        self.assertEqual(shown(), "")
        (builtin / "mist_button" / "plugin.json").write_text("{")      # broken: the operator sees why
        page._refresh()
        self.assertIn("Can't be used", shown())
        self.assertFalse([b for b in page.findChildren(QPushButton) if b.text() == "Uninstall"])

    def test_design_ready(self):
        self.manager.install_bytes(_example_zip())
        self.manager.set_enabled("mist_button", True)
        self.assertTrue(self.manager.design_ready("mist_button"))      # says nothing
        plugin = self.manager.running()[0][1]
        plugin.design_ready = lambda: False
        self.assertFalse(self.manager.design_ready("mist_button"))
        plugin.design_ready = lambda: 1 / 0
        self.assertFalse(self.manager.design_ready("mist_button"))
        self.assertEqual(len(self.problems), 1)

    def test_the_cad_design_is_built_in(self):
        from cnc_ui.plugins import BUILTIN_DIR
        manager = PluginManager(self.bridge, self.dir, self.state, builtin_dir=BUILTIN_DIR)
        cad = manager.get("cad_kernel")
        self.assertTrue(cad.builtin)
        self.assertIsNotNone(cad.manifest, cad.error)

    def test_mist_button_plugin(self):
        self.manager.install_bytes(_example_zip())
        self.assertFalse(self.manager.is_enabled("mist_button"))  # installed, not enabled
        self.assertTrue(self.manager.set_enabled("mist_button", True))
        self.assertEqual(self.state.ids, {"mist_button"})

        self.assertFalse(self.manager.icon("mist_button").isNull())  # plugin.json "icon"
        page = self.manager.create_page("mist_button", None)
        button = page.findChild(QPushButton)
        self.assertFalse(button.isEnabled())  # machine off
        self.bridge.machineOnChanged.emit(True)
        self.assertTrue(button.isEnabled())

        button.click()
        self.assertEqual(self.bridge.calls, [("mist", True)])
        self.assertFalse(button.isChecked())  # follows the machine, not the tap
        self.bridge.coolantChanged.emit(True, False)
        self.assertTrue(button.isChecked())
        self.assertEqual(button.text(), "Mist ON")
        button.click()
        self.assertEqual(self.bridge.calls[-1], ("mist", False))

        self.manager.set_enabled("mist_button", False)
        self.assertFalse(self.manager.is_running("mist_button"))
        self.bridge.coolantChanged.emit(False, False)  # no longer reaches the plugin
        self.assertEqual(self.problems, [])
        page.deleteLater()

    def test_permissions_are_enforced(self):
        self._install({
            "plugin.json": _manifest(permissions=["status"]),
            "plugin.py": (
                "def create_plugin(context):\n"
                "    context.machine.set_mist(True)\n"
            ),
        })
        self.assertFalse(self.manager.set_enabled("demo_plugin", True))
        self.assertEqual(self.bridge.calls, [])
        self.assertIn("PluginPermissionError", self.problems[0])
        self.assertFalse(self.manager.is_enabled("demo_plugin"))

    def test_broken_plugin_does_not_break_the_app(self):
        self._install({"plugin.json": _manifest(), "plugin.py": "raise RuntimeError('boom')"})
        self.assertFalse(self.manager.set_enabled("demo_plugin", True))
        self.assertIn("boom", self.problems[0])
        self.assertNotIn("lyemna_plugins.demo_plugin", sys.modules)

    def test_mdi_is_one_checked_line(self):
        self._install({
            "plugin.json": _manifest(permissions=["mdi"]),
            "plugin.py": "def create_plugin(context):\n    return context\n",
        })
        self.manager.set_enabled("demo_plugin", True)
        context = self.manager.running()[0][1]
        context.machine.mdi("G0 Z10")
        for bad in ("G0 Z10\nM2", "", "G1" * 200, 5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                context.machine.mdi(bad)
        with self.assertRaises(PluginPermissionError):
            context.machine.set_flood(True)
        self.assertEqual(self.bridge.calls, [("mdi", "G0 Z10")])

    def test_estop_needs_its_permission_and_never_releases(self):
        self._install({
            "plugin.json": _manifest(permissions=["estop"]),
            "plugin.py": "def create_plugin(context):\n    return context\n",
        })
        self.manager.set_enabled("demo_plugin", True)
        machine = self.manager.running()[0][1].machine
        machine.estop()
        self.assertEqual(self.bridge.calls, [("estop",)])
        # No command a plugin could re-arm the machine with
        # (machine_on / estopped are read-only state flags).
        for name in ("estop_reset", "release_estop", "reset_estop", "machine_on"):
            self.assertFalse(callable(getattr(machine, name, None)), name)
        with self.assertRaises(PluginPermissionError):
            machine.mdi("G0 Z10")

    def test_failed_page_leaves_nothing_behind(self):
        from cnc_ui.widgets.plugins_page import PluginsPage

        self._install({
            "plugin.json": _manifest(),
            "plugin.py": (
                "from PySide6.QtWidgets import QPushButton, QWidget\n"
                "class P:\n"
                "    def create_page(self, parent):\n"
                "        page = QWidget(parent)\n"
                "        QPushButton('half built', page)\n"
                "        raise AttributeError('no such member')\n"
                "def create_plugin(context):\n"
                "    return P()\n"
            ),
        })
        page = PluginsPage()
        page.bind(self.manager)
        self.manager.set_enabled("demo_plugin", True)
        self.assertEqual(page.tab_names(), [])
        self.assertIn("no such member", self.problems[0])
        self.assertEqual([b.text() for b in page.findChildren(QPushButton)], ["Manage Plugins"])

    def test_start_runs_enabled_plugins(self):
        self.manager.install_bytes(_example_zip())
        self.state.ids = {"mist_button", "not_installed"}
        manager = PluginManager(self.bridge, self.dir, self.state)
        manager.start()
        self.assertTrue(manager.is_running("mist_button"))
        manager.shutdown()

    def test_uninstall(self):
        self.manager.install_bytes(_example_zip())
        self.manager.set_enabled("mist_button", True)
        self.manager.uninstall("mist_button")
        self.assertEqual(self.manager.installed(), [])
        self.assertEqual(self.state.ids, set())


if __name__ == "__main__":
    unittest.main()

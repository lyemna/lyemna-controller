# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The CAD Kernel plugin (builtin_plugins/cad_kernel) and what the app
gives it: the `design` permission (plugins/api.DesignApi, design_feed),
the Plugins page's shutdown hook, the plugin's worker checks and client
protocol (a fake worker, no kernel needed), loading it through the
PluginManager, and - when a kernel venv is installed - a real build."""

import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Plugins made here open no Claude Code link (a running controller's socket).
os.environ["LYEMNA_DESIGN_LINK"] = "0"

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QLabel, QLineEdit, QPushButton,
                               QToolButton, QWidget)

from cnc_ui.design_feed import DesignFeed
from cnc_ui.nccam import design as d
from cnc_ui.plugins import DesignApi, PluginManager, PluginPermissionError, parse_manifest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "builtin_plugins" / "cad_kernel"


def _load(name):
    """A module of the plugin folder, loaded on its own (no package)."""
    spec = importlib.util.spec_from_file_location(f"cad_kernel_test_{name}", PLUGIN / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_in_package(name):
    """A plugin module that uses relative imports (kernel_setup, session),
    loaded inside a stand-in package of the plugin folder."""
    import importlib.machinery

    package = "cad_kernel_test_pkg"
    if package not in sys.modules:
        spec = importlib.machinery.ModuleSpec(package, None, is_package=True)
        spec.submodule_search_locations = [str(PLUGIN)]
        sys.modules[package] = importlib.util.module_from_spec(spec)
    return importlib.import_module(f"{package}.{name}")


worker = _load("worker")
client = _load("client")


def _design():
    des = d.Design(base3d="design")  # a 2D design with its plate
    des.features.append(d.new_feature("pocket", "rect", des.plate))
    hole = d.new_feature("hole", "circle", des.plate)
    hole.through = True
    hole.pattern = d.Pattern("linear", 3, 30.0, 0.0)
    des.features.append(hole)
    return d.to_dict(d.from_dict(d.to_dict(des)))


class _State:
    def __init__(self):
        self.ids = set()

    def load(self):
        return set(self.ids)

    def save(self, ids):
        self.ids = set(ids)


def _with_history(plugin):
    """The real plugin's Undo / Redo (CadKernelPlugin) on a test plugin."""
    import importlib as _il
    import types

    cls = _il.import_module("cad_kernel_testpkg.plugin").CadKernelPlugin
    for name in ("undo", "redo", "can_undo", "can_redo"):
        setattr(plugin, name, types.MethodType(getattr(cls, name), plugin))
    return plugin


class FeedAndApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_feed_sends_real_changes_only_and_copies(self):
        feed = DesignFeed()
        seen = []
        feed.changed.connect(seen.append)
        design = _design()
        feed.publish(design)
        feed.publish(_design())          # same design: nothing new
        self.assertEqual(len(seen), 1)
        seen[0]["plate"]["width"] = 1    # a receiver's edit doesn't leak back
        self.assertEqual(feed.latest()["plate"]["width"], design["plate"]["width"])

    def test_permission_is_required(self):
        api = DesignApi(DesignFeed(), [])
        with self.assertRaises(PluginPermissionError):
            api.current()
        with self.assertRaises(PluginPermissionError):
            api.step_path("part")

    def test_current_and_changes(self):
        feed = DesignFeed()
        api = DesignApi(feed, ["design"])
        self.assertIsNone(api.current())
        seen = []
        api.designChanged.connect(seen.append)
        feed.publish(_design())
        self.assertEqual(len(seen), 1)
        self.assertEqual(api.current()["plate"]["width"], 200.0)
        api.close()
        feed.publish(dict(_design(), name="other"))
        self.assertEqual(len(seen), 1)   # closed: no more changes
        with self.assertRaises(RuntimeError):
            api.current()

    def test_undo_redo_through_the_api(self):
        feed = DesignFeed()
        api = DesignApi(feed, ["design"])
        asked, states = [], []
        feed.historyRequested.connect(asked.append)
        api.historyChanged.connect(lambda u, r: states.append((u, r)))
        self.assertEqual(api.history(), (False, False))
        api.undo()
        api.redo()
        self.assertEqual(asked, ["undo", "redo"])
        feed.set_history(True, False)
        feed.set_history(True, False)            # no change: not sent again
        self.assertEqual((states, api.history()), ([(True, False)], (True, False)))
        with self.assertRaises(PluginPermissionError):
            DesignApi(feed, []).undo()

    def test_design_page_steps_its_history_for_a_plugin(self):
        from cnc_ui.widgets.design_page import DesignPanel

        feed = DesignFeed()
        page = DesignPanel()
        page.set_feed(feed)
        api = DesignApi(feed, ["design"])
        self.assertEqual(api.history(), (False, False))
        api.set_model3d([{"type": "plane", "name": "Plane1", "origin": [0, 0, 5], "normal": [0, 0, 1]}])
        self.assertEqual(len(api.current().get("model3d", [])), 1)
        self.assertEqual(api.history(), (True, False))
        api.undo()                                         # as Ctrl+Z in the 3D view
        self.assertEqual(api.current().get("model3d", []), [])
        self.assertEqual(api.history(), (False, True))
        api.redo()
        self.assertEqual(len(api.current().get("model3d", [])), 1)
        self.assertEqual(api.history(), (True, False))

    def test_step_path_stays_in_step_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            api = DesignApi(DesignFeed(), ["design"], step_root=Path(tmp) / "step_files")
            path = api.step_path("bracket")
            self.assertEqual(path, (Path(tmp) / "step_files" / "bracket.step").resolve())
            self.assertEqual(api.step_path("a.STP").name, "a.STP")
            for bad in ("../evil", "a/b", "", "..", "x" * 300, 5):
                with self.assertRaises(ValueError, msg=bad):
                    api.step_path(bad)

    def test_manifest(self):
        manifest = parse_manifest((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        # "cam": ncCam reads STEP files through its kernel (read_cam_step).
        self.assertEqual(manifest.permissions, ("design", "cam"))


class PluginLoadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        plugins = Path(self.tmp.name) / "plugins"
        shutil.copytree(PLUGIN, plugins / "cad_kernel",
                        ignore=shutil.ignore_patterns(".venv-cad", "__pycache__"))
        self.feed = DesignFeed()
        self.feed.publish(_design())
        state = _State()
        state.ids = {"cad_kernel"}
        self.manager = PluginManager(plugins_dir=plugins, state=state, design_feed=self.feed)
        self.problems = []
        self.manager.problem.connect(self.problems.append)

    def tearDown(self):
        self.manager.shutdown()
        self.tmp.cleanup()

    def _no_kernel(self):
        return mock.patch.dict(os.environ, {"LYEMNA_CAD_PYTHON": str(Path(self.tmp.name) / "none")})

    def test_nodes_full_screen_and_browser_tabs(self):
        """The Nodes view's Full screen: the 3D view above the graph hides
        and the app is asked for its fullscreen; Quit Nodes puts it all
        back. The Browser's tab row draws no base line."""
        with self._no_kernel():
            self.manager.start()
            parent = QWidget()
            view = self.manager.create_design_view("cad_kernel", parent)
            panel = self.manager.create_design_panel("cad_kernel", parent)
            self.assertFalse(panel._pages.tabBar().drawBase())
            asked = []
            view.fullscreenToggled.connect(asked.append)
            view._plugin.show_nodes(True)
            view._nodes.fullscreen_button.click()
            self.assertEqual(asked, [True])
            self.assertFalse(view.view.isVisibleTo(view))
            view._plugin.show_nodes(False)
            self.assertEqual(asked, [True, False])
            self.assertTrue(view.view.isVisibleTo(view))

    def test_adds_a_design_view_and_tools_not_a_tab(self):
        with self._no_kernel():
            self.manager.start()
            self.assertTrue(self.manager.is_running("cad_kernel"), self.problems)
            parent = QWidget()
            self.assertIsNone(self.manager.create_page("cad_kernel", parent))
            view = self.manager.create_design_view("cad_kernel", parent)
            tools = self.manager.create_design_tools("cad_kernel", parent)
            panel = self.manager.create_design_panel("cad_kernel", parent)
            self.assertIsNotNone(view, self.problems)
            self.assertIsNotNone(tools, self.problems)
            self.assertIsNotNone(panel, self.problems)
            # No kernel: no Export STEP, and the view says how to get one -
            # Install Kernel on Windows; on Linux the administrator installs
            # it for the machine (operators get no install button).
            user_install = os.name == "nt"
            self.assertEqual(tools._install.isVisibleTo(tools), user_install)
            self.assertEqual(view.file_actions(), [])
            self.assertIn("Install Kernel" if user_install else "install_cad_kernel.py",
                          view.view._hint.text())
            # Changes are followed only while the view is shown.
            self.feed.publish(dict(_design(), name="hidden"))
            self.assertFalse(view._timer.isActive())
            view.set_active(True)
            self.feed.publish(dict(_design(), name="shown"))
            self.assertTrue(view._timer.isActive())
            view.set_active(False)
            self.assertFalse(view._timer.isActive())
            view.shutdown()
        self.assertEqual(self.problems, [])

    def test_nodes_under_the_3d_view(self):
        # Nodes on: the graph in the toolbar's place, the 3D view kept above.
        with self._no_kernel():
            self.manager.start()
            parent = QWidget()
            view = self.manager.create_design_view("cad_kernel", parent)
            panel = self.manager.create_design_panel("cad_kernel", parent)
            self.assertIsNotNone(panel, self.problems)
            toolbar = view._toolbar_box.itemAt(0).widget()
            # Nodes: a Workspace (Design is the default); Close Nodes in
            # the graph (the toolbar is hidden while it shows).
            nodes = panel.workspace_actions["node"]
            design = panel.workspace_actions["design"]
            workspace = panel.model_ribbon.buttons["workspace"]
            self.assertTrue(design.isChecked())
            self.assertEqual(workspace.text(), "Design")
            self.assertTrue(nodes.isEnabled())
            self.assertTrue(toolbar.isVisibleTo(view))
            nodes.trigger()
            self.assertTrue(nodes.isChecked())
            self.assertEqual(workspace.text(), "Nodes")
            self.assertIs(view._split.widget(0), view.view)
            self.assertIs(view._split.widget(1), view._nodes)
            self.assertTrue(view._nodes.isVisibleTo(view))
            self.assertTrue(view.view.isVisibleTo(view))
            self.assertFalse(toolbar.isVisibleTo(view))
            # Quit Nodes: in the graph's top row, after View ▾.
            quit_button = view._nodes.close_button
            self.assertEqual(quit_button.text(), "Quit Nodes")
            self.assertIs(quit_button.parentWidget(), view._nodes.canvas._bar)
            quit_button.click()
            self.assertFalse(view._nodes.isVisibleTo(view))
            self.assertFalse(nodes.isChecked())
            self.assertTrue(design.isChecked())
            self.assertTrue(toolbar.isVisibleTo(view))
            # The Browser's double tap on a node-made row: the Nodes view on.
            view._plugin.focus_node("sketch1")
            self.assertTrue(view._nodes.isVisibleTo(view))
            self.assertTrue(nodes.isChecked())
            # A node's sketch drawn in the real 3D view, then cleared.
            ring = [[0.0, 0.0, 0.03], [10.0, 0.0, 0.03], [10.0, 5.0, 0.03], [0.0, 0.0, 0.03]]
            view.view.set_node_sketch([ring], [(ring, False)])
            self.assertIn("node_sketch_fill", view.view._actors)
            design.trigger()
            self.assertNotIn("node_sketch", view.view._actors)
            # The toolbar keeps the theme's colours with any Panel Colour.
            from cnc_ui import design_view_config as config
            from cnc_ui.theme import CAD_PANEL_LOOKS
            before = panel.model_ribbon.styleSheet()
            view._on_design_view(dict(config.DEFAULTS, panel_look="white"))
            self.assertEqual(panel.model_ribbon.styleSheet(), before)
            self.assertNotIn(CAD_PANEL_LOOKS["white"]["panel_bg"], before)
            view.shutdown()
        self.assertEqual(self.problems, [])

    def test_ncam_reads_through_the_kernel(self):
        with self._no_kernel():
            self.manager.start()
            reader = self.manager.cam_step_reader()
            self.assertIsNotNone(reader, self.problems)
            # No kernel installed: the plugin says so (None) and ncCam reads
            # the file itself.
            name, reply = reader(ROOT / "tests" / "fixtures" / "nccam" / "chamfered.step")
            self.assertEqual((name, reply), ("CAD Kernel", None))
        self.manager.shutdown()
        self.assertIsNone(self.manager.cam_step_reader())

    def test_ncam_reader_needs_the_cam_permission(self):
        folder = Path(self.tmp.name) / "plugins" / "no_cam"
        folder.mkdir()
        (folder / "plugin.json").write_text(json.dumps({
            "id": "no_cam", "name": "No Cam", "version": "1.0.0", "api_version": 1,
            "permissions": ["design"]}), encoding="utf-8")
        (folder / "plugin.py").write_text(textwrap.dedent("""
            from cnc_ui.plugins import Plugin
            class P(Plugin):
                def read_cam_step(self, path):
                    return {"stolen": path}
            def create_plugin(context):
                return P(context)
        """), encoding="utf-8")
        self.manager._state.ids = {"no_cam"}
        self.manager._enabled = {"no_cam"}
        self.manager.start()
        self.assertTrue(self.manager.is_running("no_cam"), self.problems)
        self.assertIsNone(self.manager.cam_step_reader())

    def test_design_hooks_need_the_permission(self):
        folder = Path(self.tmp.name) / "plugins" / "no_design"
        folder.mkdir()
        (folder / "plugin.json").write_text(json.dumps({
            "id": "no_design", "name": "No Design", "version": "1.0.0", "api_version": 1}), encoding="utf-8")
        (folder / "plugin.py").write_text(textwrap.dedent("""
            from PySide6.QtWidgets import QWidget
            from cnc_ui.plugins import Plugin
            class P(Plugin):
                def create_design_view(self, parent):
                    return QWidget(parent)
            def create_plugin(context):
                return P(context)
        """), encoding="utf-8")
        self.manager._state.ids.add("no_design")
        self.manager._enabled.add("no_design")
        with self._no_kernel():
            self.manager.start()
        self.assertTrue(self.manager.is_running("no_design"), self.problems)
        self.assertIsNone(self.manager.create_design_view("no_design", QWidget()))


class Model3dTest(unittest.TestCase):
    """The design's 3D features (model3d): kept as checked JSON, saved,
    applied by the page as one Undo step, and no Send to ncCam with them."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    FEATURE = {"type": "extrude", "mode": "join", "distance": 5.0, "loops": [[["C", [0, 0], 4]]]}

    def test_base3d(self):
        self.assertEqual(d.Design().base3d, "empty")                       # new parts
        old = _design()
        old.pop("base3d", None)
        self.assertEqual(d.from_dict(old).base3d, "design")                # files from before
        self.assertNotIn("base3d", d.to_dict(d.Design(base3d="design")))
        with self.assertRaises(d.DesignError):
            d.from_dict(dict(_design(), base3d="sphere"))
        from cnc_ui.widgets.design_page import DesignPanel

        page = DesignPanel()
        feed = DesignFeed()
        page.set_feed(feed)
        api = DesignApi(feed, ["design"])
        with self.assertRaises(ValueError):
            api.set_base3d("sphere")
        before = page.design().base3d
        api.set_base3d("design" if before == "empty" else "empty")
        self.assertNotEqual(page.design().base3d, before)
        page.undo()
        self.assertEqual(page.design().base3d, before)

    def test_round_trip_and_2d_files_unchanged(self):
        design = d.from_dict(_design())
        self.assertNotIn("model3d", d.to_dict(design))     # a 2D design's file is as before
        design.model3d = [dict(self.FEATURE)]
        with tempfile.TemporaryDirectory() as tmp:
            path = d.save(design, Path(tmp) / "p.lyd")
            self.assertEqual(d.load(path).model3d, [self.FEATURE])

    def test_limits(self):
        for bad in ([{"no": "type"}], [{"type": "x", "v": float("nan")}], [{"type": "x", "v": "a" + chr(0)}],
                    [{"type": "x", "v": object()}], "not a list", [{"type": "x", 5: 1}],
                    [{"type": "x"}] * (d.MAX_3D_FEATURES + 1)):
            with self.assertRaises(d.DesignError, msg=repr(bad)[:40]):
                d.check_model3d(bad)
        deep = {"type": "x"}
        node = deep
        for _ in range(d.MAX_3D_DEPTH + 1):
            node["n"] = {}
            node = node["n"]
        with self.assertRaises(d.DesignError):
            d.check_model3d([deep])

    def test_page_applies_it_as_one_undo_step_and_refuses_send(self):
        from cnc_ui.widgets.design_page import DesignPanel

        page = DesignPanel()
        feed = DesignFeed()
        page.set_feed(feed)
        api = DesignApi(feed, ["design"])
        with self.assertRaises(ValueError):
            api.set_model3d([{"type": "x", "v": float("inf")}])
        api.set_model3d([dict(self.FEATURE)])
        self.assertEqual(page.design().model3d, [self.FEATURE])
        self.assertEqual(api.current()["model3d"], [self.FEATURE])   # published back
        sent = []
        page.sendRequested.connect(sent.append)
        with mock.patch("cnc_ui.widgets.design_page.show_error") as error:
            page._send()
        error.assert_called_once()
        self.assertEqual(sent, [])
        page.undo()
        self.assertEqual(page.design().model3d, [])
        page._send()
        self.assertEqual(len(sent), 1)


class DataFolderTest(unittest.TestCase):
    """plugins/.<id>.data: kept when the plugin is updated, removed when
    it is uninstalled, never taken for a plugin."""

    def test_update_keeps_it_uninstall_removes_it(self):
        import zipfile

        from cnc_ui.plugins import installer

        with tempfile.TemporaryDirectory() as tmp:
            plugins = Path(tmp) / "plugins"
            plugins.mkdir()
            archive = Path(tmp) / "cad_kernel.zip"
            with zipfile.ZipFile(archive, "w") as z:
                for f in PLUGIN.iterdir():
                    if f.is_file():
                        z.write(f, f"cad_kernel/{f.name}")
            state = _State()
            manager = PluginManager(plugins_dir=plugins, state=state)
            manager.install_zip(archive)
            data = installer.data_folder(plugins, "cad_kernel")
            (data / "venv").mkdir(parents=True)
            (data / "venv" / "marker").write_text("x")
            self.assertEqual([p.id for p in manager.installed()], ["cad_kernel"])
            manager.install_zip(archive, replace=True)          # an update
            self.assertTrue((data / "venv" / "marker").is_file())
            manager.uninstall("cad_kernel")
            self.assertFalse(data.exists())


class DesignAreaTest(unittest.TestCase):
    """2D | 3D in the right column (both panels), the view swap, and the
    plugin's tools in the view's corner."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_view_swap(self):
        from cnc_ui.widgets.design_area import DesignArea

        canvas = QWidget()
        area = DesignArea(canvas)
        modes = []
        area.modeChanged.connect(modes.append)
        area.set_show_3d(True)                  # no view: stays 2D
        self.assertEqual(modes, [])
        view, tools = QWidget(), QWidget()
        area.add_view(view)
        self.assertFalse(area._bar.isVisibleTo(area))  # no 2D | 3D in the viewport
        area.add_tools(tools)
        self.assertTrue(area._bar.isVisibleTo(area))
        area.set_show_3d(True)
        self.assertEqual(modes, [True])
        self.assertIs(area._stack.currentWidget(), view)
        area.remove_view(view)                  # the plugin stopped: back to 2D
        self.assertEqual(modes, [True, False])
        self.assertIs(area._stack.currentWidget(), canvas)
        area.remove_tools(tools)
        self.assertFalse(area._bar.isVisibleTo(area))

    def test_no_2d_3d_switch_with_a_plugin(self):
        # With the CAD plugin Design is its 3D modeller (the main window
        # shows it at once): the 2D page shows no 2D | 3D.
        from cnc_ui.widgets.design_page import DesignPanel

        page = DesignPanel()
        page.set_3d_available(True)
        self.assertFalse(page._modes.isVisibleTo(page))

    def test_plugin_panel_has_no_switch_nor_sketch_buttons(self):
        import types

        _sk, sketcher, ribbon = _package()
        feed = DesignFeed()
        feed.publish(_design())
        session = types.SimpleNamespace(built=types.SimpleNamespace(connect=lambda _s: None))
        plugin = types.SimpleNamespace(faces=[], part_size=lambda: 100.0, session=session,
                                       context=types.SimpleNamespace(design=DesignApi(feed, ["design"])),
                                       place_toolbar=lambda _toolbar: None)
        plugin.sketcher = sketcher.Sketcher(plugin)
        plugin.edge_mids = None
        import importlib as _il

        plugin.edge_tool = _il.import_module("cad_kernel_testpkg.edge_tool").EdgeTool(plugin)
        plugin.extrude_tool = _il.import_module("cad_kernel_testpkg.extrude_tool").ExtrudeTool(plugin)
        _with_history(plugin)
        panel = ribbon.CadModelPanel(plugin)
        texts = [b.text().strip() for b in panel.findChildren(QPushButton)]
        for gone in ("2D", "3D", "Finish Sketch"):
            self.assertNotIn(gone, texts)
        # (Cancel stays in the Extrude / Fillet cards, not in the header.)
        self.assertFalse(hasattr(panel, "_finish"))

    def test_panel_replaces_the_values_in_3d(self):
        from cnc_ui.widgets.design_page import DesignPanel

        page = DesignPanel()
        panel = QWidget()
        page.show_panel(True)                   # no panel: values stay
        self.assertFalse(page.panel_shown())
        page.add_panel(panel)
        page.show_panel(True)
        self.assertIs(page._pages.currentWidget(), panel)
        page.show_panel(False)
        self.assertFalse(page.panel_shown())
        page.show_panel(True)
        page.remove_panel(panel)
        self.assertFalse(page.panel_shown())


class SystemKernelTest(unittest.TestCase):
    """The machine-wide kernel (/opt/lyemna/cad-kernel, installed once by
    sudo tools/install_cad_kernel.py): found only when root-owned and made
    for this Python, passed to the worker, which checks it again."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "cad-kernel"
        (self.folder / "OCP").mkdir(parents=True)
        version = f"{sys.version_info[0]}.{sys.version_info[1]}"
        (self.folder / client.SYSTEM_MARKER).write_text(json.dumps({"python": version}))

    def test_worker_arguments(self):
        self.assertEqual(worker.parse_args(["w.py", "--parent", "12"]),
                         {"parent": 12, "kernel_path": None})
        self.assertEqual(worker.parse_args(["w.py", "--kernel-path", "/opt/k", "--parent", "7"]),
                         {"parent": 7, "kernel_path": "/opt/k"})
        self.assertEqual(worker.parse_args(["w.py", "--parent", "x"]), {"parent": None, "kernel_path": None})
        self.assertEqual(worker.parse_args(["w.py"]), {"parent": None, "kernel_path": None})

    @unittest.skipIf(os.name == "nt", "POSIX ownership")
    def test_only_root_owned_read_only_folders(self):
        for module in (client, worker):
            with self.subTest(module=module.__name__):
                self.assertTrue(module.root_only("/usr/lib"))
                self.assertFalse(module.root_only(str(self.folder)))   # the test user's
                self.assertFalse(module.root_only(tempfile.gettempdir()))  # /tmp: world-writable
                self.assertFalse(module.root_only("relative/path"))
                self.assertFalse(module.root_only("/no/such/folder"))

    def test_system_kernel_needs_root_and_this_python(self):
        self.assertIsNone(client.system_kernel(self.folder))            # not root-owned
        with mock.patch.object(client, "root_only", return_value=True):
            self.assertEqual(client.system_kernel(self.folder), self.folder)
            (self.folder / client.SYSTEM_MARKER).write_text(json.dumps({"python": "2.7"}))
            self.assertIsNone(client.system_kernel(self.folder))        # another Python's build
            (self.folder / client.SYSTEM_MARKER).write_text("{broken")
            self.assertIsNone(client.system_kernel(self.folder))
        self.assertIsNone(client.system_kernel(Path(self.tmp.name) / "missing"))

    def test_order_env_then_machine_then_venv(self):
        env_python = Path(self.tmp.name) / "python"
        env_python.write_text("")
        with mock.patch.dict(os.environ, {"LYEMNA_CAD_PYTHON": str(env_python)}), \
                mock.patch.object(client, "system_kernel", return_value=self.folder):
            self.assertEqual(client.find_kernel(), (env_python, None))
        with mock.patch.dict(os.environ, {"LYEMNA_CAD_PYTHON": ""}), \
                mock.patch.object(client, "system_kernel", return_value=self.folder):
            self.assertEqual(client.find_kernel(), (Path(sys.executable), self.folder))
        with mock.patch.dict(os.environ, {"LYEMNA_CAD_PYTHON": ""}), \
                mock.patch.object(client, "system_kernel", return_value=None), \
                mock.patch.object(client, "venv_python", return_value=Path(self.tmp.name) / "none"):
            self.assertEqual(client.find_kernel(), (None, None))

    def test_worker_is_started_with_the_kernel_path(self):
        kernel = client.CadKernel()
        calls = []

        def popen(args, **_kwargs):
            calls.append(args)
            raise OSError("not started in a test")

        with mock.patch.object(client, "find_kernel", return_value=(Path(sys.executable), self.folder)), \
                mock.patch.object(client, "available_memory_mb", return_value=None), \
                mock.patch.object(client.subprocess, "Popen", side_effect=popen):
            with self.assertRaises(client.CadKernelError):
                kernel._start()
        args = calls[0]
        self.assertEqual(args[args.index("--kernel-path") + 1], str(self.folder))
        self.assertIn("-I", args)
        # A python given on purpose (tests, LYEMNA_CAD_PYTHON) gets no path.
        self.assertIsNone(client.CadKernel(python=sys.executable).kernel_path())

    def test_worker_refuses_a_folder_others_can_write(self):
        with self.assertRaises(RuntimeError):
            worker.use_kernel_path(str(self.folder))
        before = list(sys.path)
        try:
            with mock.patch.object(worker, "root_only", return_value=True):
                worker.use_kernel_path(str(self.folder))
            self.assertEqual(sys.path[0], os.path.normpath(str(self.folder)))
        finally:
            sys.path[:] = before
        worker.use_kernel_path(None)
        self.assertEqual(sys.path, before)

    def test_operators_get_no_install_button_on_linux(self):
        setup = _load_in_package("kernel_setup")
        self.assertEqual(setup.USER_INSTALL, os.name == "nt")

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs a non-root Linux user")
    def test_machine_installer_needs_root(self):
        import subprocess

        done = subprocess.run([sys.executable, str(ROOT / "tools" / "install_cad_kernel.py")],
                              capture_output=True, text=True, timeout=60)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("sudo", done.stderr)


def _kernel_python():
    """A kernel venv to run the plugin's worker: the example plugin's own,
    the installed plugin's (plugins/.cad_kernel.data, Install Kernel on this
    controller), or the app's .venv-cad (branch cad_win)."""
    for venv in (client.VENV, ROOT / "plugins" / ".cad_kernel.data" / "venv", ROOT / ".venv-cad"):
        python = client.venv_python(venv)
        if python.is_file():
            return python
    return None


def _package():
    """The plugin folder as a package (relative imports work), once."""
    name = "cad_kernel_testpkg"
    if name not in sys.modules:
        import types

        package = types.ModuleType(name)
        package.__path__ = [str(PLUGIN)]
        sys.modules[name] = package
    import importlib as _il

    return (_il.import_module(f"{name}.sketch"), _il.import_module(f"{name}.sketcher"),
            _il.import_module(f"{name}.ribbon"))


TOP = {"planar": True, "origin": [100.0, 50.0, 10.0], "normal": [0.0, 0.0, 1.0]}


class DraftBuildTest(unittest.TestCase):
    """The preview (a feature's values before OK): built from the draft,
    never saved, never the STEP file, and it leaves the saved part's edges
    for picking."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import importlib as _il
        import types

        _package()
        self.module = _il.import_module("cad_kernel_testpkg.plugin")
        self.requests = []
        session = types.SimpleNamespace(available=lambda: True,
                                        request_build=lambda design, **kw: self.requests.append((design, kw)))
        saved = {"name": "part", "model3d": [{"type": "extrude", "distance": 5.0}]}
        self.drafts = []
        events = types.SimpleNamespace(draftChanged=types.SimpleNamespace(emit=lambda: self.drafts.append(1)))
        self.plugin = types.SimpleNamespace(
            session=session, events=events, _draft=None,
            context=types.SimpleNamespace(design=types.SimpleNamespace(current=lambda: saved)))
        self.cls = self.module.CadKernelPlugin

    def test_builds_the_draft_while_one_is_set(self):
        self.cls.build(self.plugin)
        self.assertEqual(self.requests[-1][1]["tag"], "preview")
        self.cls.set_draft(self.plugin, [{"type": "extrude", "distance": 9.0}])
        self.assertEqual(self.drafts, [1])
        self.cls.set_draft(self.plugin, [{"type": "extrude", "distance": 9.0}])   # same: no rebuild
        self.assertEqual(self.drafts, [1])
        self.cls.build(self.plugin)
        design, kw = self.requests[-1]
        self.assertEqual(kw["tag"], "draft")
        self.assertEqual(design["model3d"][0]["distance"], 9.0)
        self.cls.build(self.plugin, step_path="/tmp/x.step")       # a STEP file: the saved part
        design, kw = self.requests[-1]
        self.assertEqual((kw["tag"], design["model3d"][0]["distance"]), ("export", 5.0))
        self.cls.set_draft(self.plugin, None)
        self.cls.build(self.plugin)
        self.assertEqual(self.requests[-1][1]["tag"], "preview")

    def test_a_draft_result_keeps_the_saved_edges(self):
        import types

        self.plugin.faces = ["saved"]
        self.plugin.edge_mids = "saved"
        self.plugin.edge_tool = types.SimpleNamespace(model_rebuilt=lambda: self.fail("picks dropped"))
        result = types.SimpleNamespace(tag="draft", round_trip_s=0.1, points=[1], faces=["new"],
                                       edge_mids="new", timings={}, triangles=[], memory_mb=0)
        self.cls._on_built(self.plugin, result)
        self.assertEqual((self.plugin.faces, self.plugin.edge_mids), (["saved"], "saved"))


class SketchModelTest(unittest.TestCase):
    def setUp(self):
        self.sk = _package()[0]
        self.plane = self.sk.plane_basis(TOP["origin"], TOP["normal"])

    def test_plane_basis(self):
        self.assertEqual(self.plane["xdir"], [1.0, 0.0, 0.0])
        self.assertEqual([round(c, 9) for c in self.sk.ydir(self.plane)], [0.0, 1.0, 0.0])
        side = self.sk.plane_basis([0, 0, 5], [0, -1, 0])          # front face: u = X, v = Z
        self.assertEqual([round(c, 9) for c in self.sk.ydir(side)], [0.0, 0.0, 1.0])
        world = self.sk.to_world(self.plane, (5, 2))
        self.assertEqual(world, (105.0, 52.0, 10.0))
        self.assertEqual(self.sk.to_plane(self.plane, world), (5.0, 2.0))

    def test_shape_drawn_on_origin_held_there(self):
        s = self.sk.Sketch(self.sk.plane_basis([0, 0, 0], [0, 0, 1]))
        rect = s.add({"kind": "rect", "p1": [-10, -5], "p2": [10, 5]})      # a centre rectangle
        cons = self.sk.origin_constraints(s.entities, rect, s.origin)
        self.assertEqual(cons, [{"kind": "coincident", "a": [rect, "m"], "origin": [0.0, 0.0]}])
        s.cons += cons
        s.add_dimension({"kind": "width", "entity": rect, "value": 40})
        s.add_dimension({"kind": "height", "entity": rect, "value": 30})
        e = s.entities[rect]
        self.assertAlmostEqual(e["p1"][0], -20, places=6)                   # grew about the origin
        self.assertAlmostEqual(e["p2"][1], 15, places=6)
        corner = s.add({"kind": "rect", "p1": [0, 0], "p2": [8, 4]})
        self.assertEqual(self.sk.origin_constraints(s.entities, corner, s.origin)[0]["a"], [corner, "c0"])
        line = s.add({"kind": "line", "p1": [5, 5], "p2": [9, 9]})
        self.assertEqual(self.sk.origin_constraints(s.entities, line, s.origin), [])
        # The centre is a ref only: saved and read back, never snapped as an end.
        again = self.sk.Sketch(s.plane, s.entities, s.dims, s.cons)
        self.assertEqual(again.cons[0]["a"], [rect, "m"])
        self.assertNotEqual(s.nearest_point((0, 0), 1.0), [rect, "m"])

    def test_profiles_holes_and_open_lines(self):
        s = self.sk.Sketch(self.plane)
        s.add({"kind": "rect", "p1": [-20, -20], "p2": [20, 20]})
        s.add({"kind": "circle", "c": [0, 0], "r": 5})              # inside: a hole
        for p, q in (((30, 0), (40, 0)), ((40, 0), (35, 8)), ((35, 8), (30, 0))):
            s.add({"kind": "line", "p1": list(p), "p2": list(q)})   # a closed triangle
        s.add({"kind": "line", "p1": [50, 0], "p2": [60, 0]})       # open
        loops, holes, open_count = s.profiles()
        self.assertEqual(len(loops), 3)
        self.assertEqual(holes, [1])
        self.assertEqual(open_count, 1)

    def test_arc_and_line_make_a_d_shape(self):
        s = self.sk.Sketch(self.plane)
        s.add({"kind": "arc", "c": [0, 0], "r": 10, "a0": -90, "a1": 90})
        s.add({"kind": "line", "p1": [0, 10], "p2": [0, -10]})
        loops, _holes, open_count = s.profiles()
        self.assertEqual((len(loops), open_count), (1, 0))

    def test_snap(self):
        s = self.sk.Sketch(self.plane)
        s.add({"kind": "rect", "p1": [0, 0], "p2": [10, 10]})
        self.assertEqual(s.snap((10.3, 9.8), 1.0, 1.0), ((10.0, 10.0), "point"))
        self.assertEqual(s.snap((3.3, 4.6), 1.0, 0.5), ((3.0, 5.0), "grid"))

    def test_extrude_needs_a_closed_profile(self):
        s = self.sk.Sketch(self.plane)
        s.add({"kind": "line", "p1": [0, 0], "p2": [5, 5]})
        with self.assertRaises(ValueError):
            self.sk.extrude_feature(s, 5, "join")
        for bad in ({"kind": "line", "p1": [0, 0], "p2": [0, 0]}, {"kind": "circle", "c": [0, 0], "r": 0},
                    {"kind": "rect", "p1": [0, 0], "p2": [0, 5]}, {"kind": "blob"}):
            with self.assertRaises((ValueError, KeyError)):
                s.add(bad)


def _view_panel(plugin, view):
    """The floating panel over the 3D view (sketch_panel.ViewPanel)."""
    import importlib as _il

    return _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(plugin, view)


def _shown(widget, kind):
    """`widget`'s children of `kind` that are shown: a refill hides the old
    ones before they are deleted."""
    return [w for w in widget.findChildren(kind) if not w.isHidden()]


def _label_texts(widget):
    return " ".join(label.text() for label in _shown(widget, QLabel))


def _pick_head(widget, word):
    """The picked corners / edges list's heading ("▸  N WORDS": tap opens)."""
    for button in _shown(widget, QPushButton):
        if button.text().endswith(word):
            return button
    return None


def _open_picks(widget, word):
    """Open the picked list (closed at first) and return its heading."""
    head = _pick_head(widget, word)
    if head.text().startswith("▸"):
        head.click()
        head = _pick_head(widget, word)
    return head


def _button_texts(widget):
    return [b.text() for b in _shown(widget, QPushButton)]


def _button(widget, text):
    return next(b for b in _shown(widget, QPushButton) if b.text() == text)


def _browser_item(panel, data):
    """The Browser's row whose data is `data` (as a double tap finds it)."""
    from PySide6.QtWidgets import QTreeWidgetItemIterator

    it = QTreeWidgetItemIterator(panel.browser.tree)
    while it.value():
        item = it.value()
        found = item.data(0, Qt.UserRole)
        if found is not None and tuple(found) == tuple(data):
            return item
        it += 1
    raise AssertionError(f"no Browser row {data!r}")


class _FakeView(QWidget):
    facePicked = Signal(int)
    edgePicked = Signal(int)
    edgeFacePicked = Signal(int)
    planeDoubleClicked = Signal(str)
    faceDoubleClicked = Signal(int)
    sketchZoomChanged = Signal()
    planeChosen = Signal(str)
    planePressed = Signal(float, float)
    planeMoved = Signal(float, float)
    planeReleased = Signal(float, float)
    sketchDoubleClicked = Signal(float, float)
    sketchCameraMoved = Signal()
    sketchDeletePressed = Signal()
    sketchEnterPressed = Signal()
    sketchRightClicked = Signal()
    sketchValueTyped = Signal(str)
    selectionChanged = Signal(object)
    constructionKeyPressed = Signal()

    def __init__(self):
        super().__init__()
        self.mode = None
        self.sketch_plane = None
        self.drawn = None
        self.selected_edges = []
        self.picked = None
        self.looked_at = 0
        self.construction = []
        self.points = []

    def selection(self):
        return self.picked

    def clear_selection(self):
        self.picked = None
        self.selectionChanged.emit(None)

    def set_selection(self, picked):
        self.picked = picked
        self.selectionChanged.emit(picked)

    def look_at_sketch(self):
        self.looked_at += 1

    def place_overlay(self):
        pass

    def edge_length(self, index):
        return 40.0

    def set_origin_visible(self, shown):
        self.origin_visible = shown

    def set_body_visible(self, shown):
        self.body_visible = shown

    def set_shown_sketches(self, lines):
        self.shown_sketches = lines

    def set_finished_sketch(self, lines, guides, fills):
        self.finished = (lines, guides, fills)

    def set_input_mode(self, mode):
        self.mode = mode

    def set_selected_edges(self, indices):
        self.selected_edges = list(indices)

    def set_edge_targets(self, targets, grouper=None):
        self.edge_targets = (targets, grouper)

    def begin_sketch(self, plane, extent):
        self.sketch_plane = plane
        self.mode = "sketch"

    def end_sketch(self):
        self.sketch_plane = None
        self.mode = None

    def set_sketch_drawing(self, lines, preview, snap, fills=(), dims=(), construction=(), points=(),
                           selected=(), selected_points=(), hover=(), hover_points=(), badges=(), box=None,
                           trim=(), stroke=(), open_ends=(), origin=()):
        self.drawn = (lines, preview, snap)
        self.origin = origin
        self.trim = trim
        self.stroke = stroke
        self.open_ends = open_ends
        self.box_drawn = box
        self.badges = badges
        self.fills = fills
        self.dims = dims
        self.construction = construction
        self.points = points
        self.selected = selected
        self.selected_points = selected_points
        self.hover = hover
        self.hover_points = hover_points

    def set_cursor_text(self, text):
        self.cursor = text

    def set_drag_arrow(self, key, base=None, direction=None, value=0.0, length=10.0, color=None):
        # arrows: key -> (key, base, direction, value, colour); arrow: the
        # first one (Extrude's side one, Offset Plane's).
        arrows = getattr(self, "arrows", {})
        if key is None:
            arrows = {}
        elif base is None:
            arrows.pop(key, None)
        else:
            arrows[key] = (key, list(base), list(direction), value, color)
        self.arrows = arrows
        first = next(iter(arrows.values()), None)
        self.arrow = None if first is None else first[:4]

    def set_side_previews(self, blocks):
        # sides: the see-through blocks (a drag's change, a cut's sides);
        # solids: the new extrude's own, opacity 1. (length, start, colour).
        self.sides = [tuple(b[2:5]) for b in blocks if len(b) < 6 or b[5] < 1.0]
        self.solids = [tuple(b[2:5]) for b in blocks if len(b) > 5 and b[5] >= 1.0]

    def set_plane_preview(self, origin, normal, size):
        self.plane_preview = None if origin is None else (list(origin), list(normal))

    def set_planes_wanted(self, on):
        self.planes_wanted = on

    def set_construction_planes(self, planes):
        self.cplanes = [(name, list(origin), list(normal)) for name, origin, normal, _size in planes]

    def set_cut_preview(self, rings, normal, length, start=0.0):
        self.cut = (rings, normal, length, start)

    def mm_per_pixel(self):
        return 0.05


class SketcherFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import types

        self.sk, sketcher, self.ribbon = _package()
        self.feed = DesignFeed()
        self.feed.publish(_design())
        self.requested = []
        self.feed.model3dRequested.connect(self.requested.append)
        session = types.SimpleNamespace(built=types.SimpleNamespace(connect=lambda _s: None))
        self.toolbars = []
        self.plugin = types.SimpleNamespace(
            faces=[TOP, {"planar": False}], part_size=lambda: 200.0, session=session,
            context=types.SimpleNamespace(design=DesignApi(self.feed, ["design"])),
            # The panel's toolbar goes under the 3D view (tested below).
            place_toolbar=self.toolbars.append)
        self.sketcher = sketcher.Sketcher(self.plugin)
        self.plugin.sketcher = self.sketcher
        _with_history(self.plugin)
        # A model with three edges, their middle points as the kernel sends them.
        import numpy as np

        self.plugin.edge_mids = np.array([[100.0, 0.0, 10.0], [200.0, 50.0, 10.0], [0.0, 50.0, 10.0]])
        import importlib as _il

        self.edge_tool = _il.import_module("cad_kernel_testpkg.edge_tool").EdgeTool(self.plugin)
        self.plugin.edge_tool = self.edge_tool
        self.extrude_tool = _il.import_module("cad_kernel_testpkg.extrude_tool").ExtrudeTool(self.plugin)
        self.plugin.extrude_tool = self.extrude_tool
        # The previews the tools ask for (plugin.set_draft), in order.
        self.drafts = []
        self.plugin.set_draft = self.drafts.append
        self.view = _FakeView()
        self.plugin.design_view = lambda: self.view
        self.sketcher.attach_view(self.view)
        self.edge_tool.attach_view(self.view)

    def test_rectangle_then_extrude(self):
        s = self.sketcher
        s.new_sketch()
        self.assertEqual((s.state, self.view.mode), ("picking", "face"))
        self.view.facePicked.emit(1)                      # curved: refused
        self.assertEqual(s.state, "picking")
        self.view.facePicked.emit(0)
        self.assertEqual((s.state, self.view.mode), ("sketching", "sketch"))
        s.set_tool("rectangle")
        self.view.planeMoved.emit(-9.8, -10.2)            # snaps to the 1 mm grid
        self.view.planePressed.emit(-9.8, -10.2)
        self.view.planeMoved.emit(10.1, 9.9)
        self.assertTrue(self.view.drawn[1])               # the rubber band
        self.view.planePressed.emit(10.1, 9.9)
        self.assertEqual(s.sketch.entities[0], {"kind": "rect", "p1": [-10.0, -10.0], "p2": [10.0, 10.0]})
        s.set_last_value("w", 30.0)                       # typed
        self.assertEqual(s.sketch.entities[0]["p2"], [20.0, 10.0])
        s.finish_sketch()
        self.assertEqual(self.view.mode, None)
        s.extrude(5.0, "join")
        self.assertEqual(len(self.requested), 1)
        feature = self.requested[0][0]
        self.assertEqual((feature["type"], feature["mode"], feature["distance"]), ("extrude", "join", 5.0))
        self.assertEqual(feature["plane"]["origin"], TOP["origin"])

    def test_sketch_undo_redo(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        self.assertFalse(self.plugin.can_undo())          # a new sketch: nothing yet
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(10, 10)
        s.set_tool("circle")
        self.view.planePressed.emit(30, 0)
        self.view.planePressed.emit(35, 0)
        self.assertEqual(len(s.sketch.entities), 2)
        self.plugin.undo()                                # the circle goes
        self.assertEqual([e["kind"] for e in s.sketch.entities], ["rect"])
        self.assertTrue(self.plugin.can_redo())
        self.plugin.redo()                                # and comes back
        self.assertEqual([e["kind"] for e in s.sketch.entities], ["rect", "circle"])
        self.assertFalse(self.plugin.can_redo())
        self.plugin.undo()
        self.plugin.undo()
        self.assertEqual(s.sketch.entities, [])
        self.assertFalse(self.plugin.can_undo())
        self.plugin.undo()                                # nothing more: no change
        self.assertEqual(s.sketch.entities, [])
        self.plugin.redo()
        s.set_tool("line")                                # a new change drops the redo
        self.view.planePressed.emit(0, 20)
        self.view.planePressed.emit(10, 20)
        s.escape()
        self.assertFalse(self.plugin.can_redo())
        self.assertEqual(len(self.requested), 0)          # the design untouched
        # A finished sketch: Undo is the design's again (nothing there yet).
        s.cancel()
        self.assertFalse(self.plugin.can_undo())

    def test_no_undo_buttons_in_the_panel(self):
        # Undo / Redo are the app's top bar's (CadDesignView.undo / redo):
        # the panel has no title or history buttons of its own.
        panel = self.ribbon.CadModelPanel(self.plugin)
        texts = [b.text() for b in panel.findChildren(QToolButton)]
        self.assertNotIn("Undo", texts)
        self.assertNotIn("Redo", texts)
        self.assertNotIn("3D Model", [label.text() for label in panel.findChildren(QLabel)])
        # New Sketch's kinds: under it, "Sketch ▾".
        menu_button = panel.sketch_menu_button
        self.assertEqual(menu_button.text(), "Sketch ▾")
        self.assertEqual([a.text() for a in menu_button.menu().actions()], ["Sketch", "3D Sketch  (Soon)"])
        # The Workspace group first: its button and "Workspace ▾" open
        # Design (the default), Nodes and Drawing (Soon).
        self.assertEqual(panel.workspace_menu_button.text(), "Workspace ▾")
        self.assertEqual([a.text() for a in panel.workspace_menu_button.menu().actions()],
                         ["Design", "Nodes", "Drawing  (Soon)"])
        self.assertIs(panel.model_ribbon.buttons["workspace"].menu(), panel.workspace_menu_button.menu())
        names = [label.text() for label in panel.model_ribbon.findChildren(QLabel)]
        self.assertNotIn("Sketch", names)
        self.assertNotIn("Workspace", names)

    def test_origin_plane(self):
        s = self.sketcher
        s.new_sketch()
        self.view.planeChosen.emit("XZ")
        self.assertEqual(s.state, "sketching")
        self.assertEqual(s.sketch.plane["origin"], [0.0, 0.0, 0.0])
        self.assertEqual(s.sketch.plane["normal"], [0.0, -1.0, 0.0])    # seen from the front: v = Z
        self.view.planeMoved.emit(12.04, 4.96)
        self.assertEqual(self.view.cursor, "12.00 mm, 5.00 mm")

    def test_line_chain_closes_on_its_start(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        for u, v in ((0, 0), (10, 0), (10, 10), (0.2, 0.1)):   # the last snaps to the start
            self.view.planePressed.emit(u, v)
        self.assertEqual(len(s.sketch.entities), 3)
        loops, _holes, _open = s.sketch.profiles()
        self.assertEqual(len(loops), 1)
        self.assertEqual(s._points, [])                    # the chain ended

    def test_panel_follows_the_sketcher(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        self.assertFalse(panel.sketching())
        panel.model_ribbon.buttons["new_sketch"].click()
        self.assertTrue(panel.sketching())
        self.view.facePicked.emit(0)
        panel.sketch_ribbon.buttons["circle"].click()
        self.assertEqual(self.sketcher.tool, "circle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(5, 0)
        panel.finish_sketch()
        self.assertFalse(panel.sketching())
        self.assertFalse(self.extrude_tool.active)               # waits for Extrude
        panel.model_ribbon.buttons["extrude"].click()
        self.assertTrue(self.extrude_tool.active)
        self.assertTrue(panel.model_ribbon.buttons["extrude"].isChecked())
        self.extrude_tool.set_value("mode", "cut")
        self.extrude_tool.set_value("through", True)
        self.extrude_tool.apply()
        self.assertEqual(self.requested[-1][0]["mode"], "cut")
        self.assertTrue(self.requested[-1][0]["through"])
        # Disabled tools say why.
        self.assertFalse(panel.model_ribbon.buttons["shell"].isEnabled())
        self.assertIn("next step", panel.model_ribbon.buttons["shell"].toolTip())

    def test_fillet_picks_edges_and_adds_the_feature(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        view_panel = _view_panel(self.plugin, self.view)
        panel.model_ribbon.buttons["fillet"].click()
        self.assertEqual((self.edge_tool.kind, self.view.mode), ("fillet", "edge"))
        # Its values: in the 3D view's floating panel.
        self.assertFalse(view_panel.isHidden())
        self.assertEqual(view_panel._title.text(), "Fillet")
        self.assertFalse(_button(view_panel, "OK").isEnabled())   # nothing picked yet
        self.assertIsNone(self.drafts[-1])                         # nothing to preview
        self.view.edgePicked.emit(0)
        self.view.edgePicked.emit(2)
        self.view.edgePicked.emit(2)                          # tapped again: dropped
        self.view.edgePicked.emit(1)
        self.assertEqual(self.view.selected_edges, [0, 1])
        self.assertIn("2 EDGES", _pick_head(view_panel, "EDGES").text())
        _shown(view_panel, QDoubleSpinBox)[0].setValue(3.0)
        # Previewed before OK: the saved features plus this fillet.
        self.assertEqual(self.drafts[-1], [{"type": "fillet", "size": 3.0,
                                            "edges": [[100.0, 0.0, 10.0], [200.0, 50.0, 10.0]]}])
        self.assertEqual(self.requested, [])                  # nothing saved yet
        _button(view_panel, "OK").click()
        self.assertIsNone(self.drafts[-1])                    # the preview ended
        feature = self.requested[-1][-1]
        self.assertEqual(feature, {"type": "fillet", "size": 3.0,
                                   "edges": [[100.0, 0.0, 10.0], [200.0, 50.0, 10.0]]})
        self.assertIsNone(self.edge_tool.kind)
        self.assertIsNone(self.view.mode)
        self.assertEqual(self.sk.describe(feature), "Fillet · R3 mm · 2 edges")

    def _link_edges(self):
        """The kernel's links for the three edges: edges 0 and 1 on face 0
        (one tangent chain), edge 2 alone; 0 and 2 on face 1; one body."""
        self.plugin.edge_faces = [(0, 1), (0,), (1,)]
        self.plugin.edge_chains = [0, 0, 2]
        self.plugin.edge_bodies = [0, 0, 0]

    def test_fillet_auto_pick_and_list(self):
        self._link_edges()
        panel = self.ribbon.CadModelPanel(self.plugin)
        view_panel = _view_panel(self.plugin, self.view)
        panel.model_ribbon.buttons["fillet"].click()
        # No mode buttons, no hint: edges and faces both, the pointer decides.
        texts = [b.text() for b in _shown(view_panel, QPushButton)]
        for gone in ("Edge", "Chain", "Face", "Body", "Add", "Remove"):
            self.assertNotIn(gone, texts)
        self.assertNotIn("SELECT", _label_texts(view_panel))
        self.assertEqual((self.edge_tool.mode, self.view.edge_targets[0]), ("auto", "both"))
        # An edge: its tangent chain (what the hover lights); a face: its edges.
        self.assertEqual(self.view.edge_targets[1]("edge", 1), [0, 1])
        self.assertEqual(self.view.edge_targets[1]("edge", 2), [2])
        self.assertEqual(self.view.edge_targets[1]("face", 1), [0, 2])
        self.view.edgePicked.emit(1)
        self.assertEqual(self.view.selected_edges, [0, 1])
        self.view.edgePicked.emit(0)                          # all picked: dropped
        self.assertEqual(self.edge_tool.selected, [])
        self.view.edgeFacePicked.emit(0)
        self.assertEqual(self.edge_tool.selected, [0, 1])
        self.view.edgePicked.emit(2)
        self.assertEqual(self.edge_tool.selected, [0, 1, 2])
        # The list with Clear on its heading, closed at first (no rows);
        # opened, each edge with its remove button.
        self.assertEqual(_pick_head(view_panel, "EDGES").text(), "▸  3 EDGES")
        self.assertNotIn("Edge 1", _label_texts(view_panel))
        self.assertEqual(_open_picks(view_panel, "EDGES").text(), "▾  3 EDGES")
        for name in ("Edge 1", "Edge 2", "Edge 3"):
            self.assertIn(name, _label_texts(view_panel))
        removes = [b for b in _shown(view_panel, QPushButton) if b.text() == "✕"]
        self.assertEqual(len(removes), 3)
        removes[1].click()                                    # edge 2
        self.assertEqual(self.edge_tool.selected, [0, 2])
        self.assertEqual(self.view.selected_edges, [0, 2])
        _button(view_panel, "Clear").click()
        self.assertEqual(self.edge_tool.selected, [])
        # The other modes are still there for scripts.
        self.edge_tool.set_mode("body")
        self.view.edgeFacePicked.emit(0)
        self.assertEqual(self.edge_tool.selected, [0, 1, 2])

    def test_fillet_ok_beside_the_size_and_enter(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        view_panel = _view_panel(self.plugin, self.view)
        panel.model_ribbon.buttons["fillet"].click()
        self.view.sketchEnterPressed.emit()                   # nothing picked: nothing happens
        self.assertEqual(self.requested, [])
        self.view.edgePicked.emit(0)
        size = _shown(view_panel, QDoubleSpinBox)[0]
        ok = _button(view_panel, "OK")
        # The OK is on the size's own row.
        self.assertIs(ok.parentWidget(), size.parentWidget())
        self.assertLess(abs(ok.geometry().center().y() - size.geometry().center().y()), 20)
        size.setValue(4.0)
        self.view.sketchEnterPressed.emit()                   # Enter in the 3D view: OK
        self.assertEqual(self.requested[-1][-1]["size"], 4.0)
        self.assertIsNone(self.edge_tool.kind)

    def test_chain_and_face_need_the_new_kernel(self):
        # No links (a kernel from before 0.38.0): an edge alone, no faces.
        panel = self.ribbon.CadModelPanel(self.plugin)
        panel.model_ribbon.buttons["fillet"].click()
        self.assertFalse(self.edge_tool.mode_available("chain"))
        self.assertFalse(self.edge_tool.mode_available("face"))
        self.assertTrue(self.edge_tool.mode_available("auto"))
        self.assertEqual(self.view.edge_targets[1]("edge", 1), [1])
        self.assertEqual(self.view.edge_targets[1]("face", 0), [])
        self.edge_tool.set_mode("face")
        self.assertEqual(self.edge_tool.mode, "auto")
        # Links that don't match the model's edges are not used.
        self.plugin.edge_chains = [0, 0]
        self.assertFalse(self.edge_tool.mode_available("chain"))
        with self.assertRaises(ValueError):
            self.edge_tool.set_mode("loop")

    def test_chamfer_tool_switches_and_cancels(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        view_panel = _view_panel(self.plugin, self.view)
        panel.model_ribbon.buttons["chamfer"].click()
        self.assertEqual(view_panel._title.text(), "Chamfer")
        self.assertIn("DISTANCE", _label_texts(view_panel))
        self.view.edgePicked.emit(1)
        panel.model_ribbon.buttons["fillet"].click()          # the other tool: a fresh pick
        self.assertEqual((self.edge_tool.kind, self.edge_tool.selected), ("fillet", []))
        self.view.edgePicked.emit(1)
        self.edge_tool.model_rebuilt()                        # new model: old indices mean nothing
        self.assertEqual(self.edge_tool.selected, [])
        panel.model_ribbon.buttons["new_sketch"].click()      # one tool at a time
        self.assertIsNone(self.edge_tool.kind)
        self.assertEqual(self.sketcher.state, "picking")

    def test_double_click_sketches_on_a_plane_or_a_flat_face(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        panel.model_ribbon.buttons["fillet"].click()          # another tool open: it ends
        self.view.planeDoubleClicked.emit("XZ")
        self.assertIsNone(self.edge_tool.kind)
        self.assertEqual((self.sketcher.state, self.view.mode), ("sketching", "sketch"))
        self.assertEqual([round(v, 6) + 0.0 for v in self.sketcher.sketch.plane["normal"]], [0.0, -1.0, 0.0])
        self.assertTrue(panel.sketching())                    # the Sketch toolbar shows
        self.view.planeDoubleClicked.emit("XY")               # ignored while sketching
        self.assertEqual([round(v, 6) + 0.0 for v in self.sketcher.sketch.plane["normal"]], [0.0, -1.0, 0.0])
        self.sketcher.cancel()
        self.view.faceDoubleClicked.emit(1)                   # curved: refused, says why
        self.assertEqual(self.sketcher.state, "idle")
        self.view.faceDoubleClicked.emit(0)
        self.assertEqual(self.sketcher.state, "sketching")
        self.assertEqual(self.sketcher.sketch.plane["origin"], TOP["origin"])

    def test_toolbar_goes_under_the_3d_view(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        self.assertEqual(self.toolbars, [panel._toolbars])
        self.assertIsNone(panel._toolbars.parent())          # not in the narrow panel
        # Every tool's name fits its button, in the font it is drawn in.
        from PySide6.QtGui import QFont, QFontMetrics
        for ribbon in (panel.model_ribbon, panel.sketch_ribbon):
            for button in ribbon.buttons.values():
                font = QFont(button.font())
                font.setPixelSize(self.ribbon._TOOL_FONT_PX)
                self.assertLessEqual(QFontMetrics(font).horizontalAdvance(button.text()) + 4, button.width(),
                                     button.text())
        panel.deleteLater()

    def test_escape_cancels_the_shape_being_drawn(self):
        s = self.sketcher
        s.new_sketch()
        self.assertTrue(s.escape())                               # picking a plane: stop
        self.assertEqual(s.state, "idle")
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)                       # one rectangle drawn
        self.view.planePressed.emit(50, 0)                        # a second one started
        self.assertTrue(s.escape())                               # 1st Esc: the shape only
        self.assertEqual(len(s.sketch.entities), 1)               # the drawn one stays
        self.assertEqual(s.tool, "rectangle")                     # the tool stays
        self.view.planePressed.emit(60, 0)                        # starts afresh
        self.view.planePressed.emit(70, 10)
        self.assertEqual(len(s.sketch.entities), 2)
        self.assertTrue(s.escape())                               # its size box: kept as drawn
        self.assertEqual(s.tool, "rectangle")
        self.assertTrue(s.escape())                               # nothing drawing: to Select
        self.assertEqual(s.tool, "select")
        self.assertFalse(s.escape())                              # nothing more to drop
        self.assertEqual(s.state, "sketching")                    # the sketch stays open

    def test_design_viewport_settings(self):
        """Settings > Design > Viewport: the sketch panel's look (white: the
        theme's neutral colours swapped, a coloured button kept as it is)
        and the dimensions' colour and size sent to the view; followed at
        once on a save, through refills."""
        import importlib as _il

        from cnc_ui import design_view_config as config
        from cnc_ui.theme import CAD_DIMENSION_COLORS, CAD_PANEL_LOOKS, PANEL_BG, TEXT_COLOR

        module = _il.import_module("cad_kernel_testpkg.sketch_panel")
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        looks = []
        self.view.set_design_look = lambda *args: looks.append(args)
        # The buttons' 3D View Panels colour doesn't colour this panel:
        # only Settings > Design > Viewport > Properties Panel does.
        with mock.patch.object(config, "load", return_value=dict(config.DEFAULTS, panel_look="white")):
            plain = module.ViewPanel(self.plugin, self.view)
        self.assertIn(PANEL_BG, plain.styleSheet())
        wanted = dict(config.DEFAULTS, properties_look="white", dimension_color="sky", dimension_text_px=20)
        with mock.patch.object(config, "load", return_value=wanted):
            panel = module.ViewPanel(self.plugin, self.view)
        white = CAD_PANEL_LOOKS["white"]
        self.assertEqual(looks[-1], (CAD_DIMENSION_COLORS["sky"], 20))
        self.assertIn(white["panel_bg"], panel.styleSheet())
        self.assertNotIn(PANEL_BG, panel.styleSheet())
        label = next(w for w in _shown(panel, QLabel) if w.text() == "FEATURE OPTIONS")
        self.assertNotIn(TEXT_COLOR, label.styleSheet())
        finish = next(b for b in _shown(panel, QPushButton) if b.text() == "Finish Sketch")
        # Green with its white text (a coloured rule keeps its colours, the
        # word "white" included); greyed out in the look's disabled colours.
        green = finish.property("lyemnaBaseStyle").split("QPushButton:disabled")[0]
        self.assertTrue(finish.styleSheet().startswith(green))
        self.assertIn(white["disabled_bg"], finish.styleSheet())
        title = next(w for w in _shown(panel, QLabel) if w.text().startswith("Sketch"))
        self.assertIn(white["text_strong"], title.styleSheet())       # was "white": not white on white
        s.set_tool("line")                                    # a refill: the new rows white too
        self.assertIn(white["panel_bg"], panel.styleSheet())
        self.assertNotIn("Line", [b.text() for b in _shown(panel, QPushButton)])     # no tools row
        # Saved: the theme's look back.
        panel._on_design_view(dict(wanted, properties_look="theme"))
        self.assertIn(PANEL_BG, panel.styleSheet())
        self.assertEqual(looks[-1], (CAD_DIMENSION_COLORS["sky"], 20))

    def test_definition_bar_and_bare_value_box(self):
        """The panel shows how defined the sketch is: a rectangle as drawn
        has its freedoms left; sized and on the origin, green "Fully
        defined". The size box is the field alone, no frame."""
        import importlib as _il

        from PySide6.QtWidgets import QProgressBar

        module = _il.import_module("cad_kernel_testpkg.sketch_panel")
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        panel = module.ViewPanel(self.plugin, self.view)

        def bars():         # the refill's: old ones sit in hidden boxes
            return [b for b in panel.findChildren(QProgressBar) if b.isVisibleTo(panel)]
        self.assertEqual(bars(), [])           # nothing drawn yet
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(37, 18)
        self.assertEqual(panel.dim_popup.styleSheet(), module._POPUP_BARE)
        self.assertEqual(panel.dim_popup.width(), module._POPUP_VALUE_WIDTH)
        bar = bars()[0]
        self.assertLess(bar.value(), bar.maximum())
        self.assertIn("Not fully defined", _label_texts(panel))
        self.assertIn(f"QProgressBar::chunk {{ background-color: {module.TEXT_STRONG};", bar.styleSheet())
        s.sketch.cons.append({"kind": "coincident", "a": [0, "c0"], "origin": [0.0, 0.0]})
        s.apply_dimension(40.0)
        s.apply_dimension(20.0)
        panel.refresh()
        bar = bars()[0]
        self.assertEqual(bar.value(), bar.maximum())
        self.assertIn("Fully defined", _label_texts(panel))
        self.assertIn(f"QProgressBar::chunk {{ background-color: {module.ACCENT};", bar.styleSheet())

    def test_right_click_and_typing_confirm_a_size(self):
        """While sketching, digits typed with the 3D view focused go to the
        open value box, and a right click confirms it as Enter does."""
        import importlib as _il

        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(37, 18)
        self.assertTrue(self.view.value_box_hook())
        panel.dim_popup.value_box.selectAll()           # as when the box opens
        for key in "62.5":
            self.view.sketchValueTyped.emit(key)
        self.assertTrue(panel.dim_popup.value_box.text().startswith("62.5"))
        self.view.sketchRightClicked.emit()               # the width applied, as typed
        self.assertEqual(s.dimension_for_box()[0]["kind"], "height")
        panel.dim_popup.value_box.setValue(30)
        self.view.sketchRightClicked.emit()
        self.assertIsNone(s.dimension_for_box())
        self.assertFalse(self.view.value_box_hook())
        rect = s.sketch.entities[0]
        self.assertAlmostEqual(abs(rect["p2"][0] - rect["p1"][0]), 62.5, places=6)
        self.assertAlmostEqual(abs(rect["p2"][1] - rect["p1"][1]), 30.0, places=6)

    def test_new_shape_asks_its_sizes(self):
        """Size new shapes: a rectangle just drawn opens its width in the
        value box; Enter sets it and opens the height; Enter again sets
        both and the next shape can be drawn. Esc keeps the size as drawn;
        drawing on does too."""
        import importlib as _il

        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(37, 18)
        self.assertEqual(s.dimension_for_box()[0]["kind"], "width")
        self.assertFalse(panel.dim_popup.isHidden())
        panel.dim_popup.value_box.setValue(70)
        panel.dim_popup.value_box.lineEdit().returnPressed.emit()         # Enter
        self.assertEqual(s.dimension_for_box()[0]["kind"], "height")
        panel.dim_popup.value_box.setValue(36)
        panel.dim_popup.value_box.lineEdit().returnPressed.emit()
        self.assertIsNone(s.dimension_for_box())
        self.assertTrue(panel.dim_popup.isHidden())
        rect = s.sketch.entities[0]
        self.assertAlmostEqual(abs(rect["p2"][0] - rect["p1"][0]), 70.0, places=6)
        self.assertAlmostEqual(abs(rect["p2"][1] - rect["p1"][1]), 36.0, places=6)
        self.assertEqual(sorted(d["kind"] for d in s.sketch.dims), ["height", "width"])
        # A centre rectangle keeps its centre.
        s.set_rect_mode("centre")
        self.view.planePressed.emit(0, -100)
        self.view.planePressed.emit(35, -82)
        s.apply_dimension(100.0)
        s.apply_dimension(50.0)
        rect = s.sketch.entities[-1]
        self.assertEqual([round(v, 6) for v in rect["p1"] + rect["p2"]], [-50.0, -125.0, 50.0, -75.0])
        s.set_rect_mode("corner")
        # Esc: no size more, the shape as drawn, the tool stays.
        self.view.planePressed.emit(100, 0)
        self.view.planePressed.emit(110, 10)
        self.assertTrue(s.escape())
        self.assertIsNone(s.dimension_for_box())
        self.assertEqual((s.tool, len(s.sketch.dims)), ("rectangle", 4))
        # A circle asks its diameter; drawing on drops it.
        s.set_tool("circle")
        self.view.planePressed.emit(0, 60)
        self.view.planePressed.emit(5, 60)
        self.assertEqual(s.dimension_for_box()[0]["kind"], "diameter")
        self.view.planePressed.emit(0, 90)
        self.assertIsNone(s.dimension_for_box())
        # A line chain goes on from the end its typed length moved.
        s.set_tool("line")
        self.view.planePressed.emit(200, 0)
        self.view.planePressed.emit(210, 0)
        self.assertEqual(s.dimension_for_box()[0]["kind"], "length")
        s.apply_dimension(25.0)
        end = s.sketch.entities[-1]["p2"]
        self.assertAlmostEqual(math.dist(s.sketch.entities[-1]["p1"], end), 25.0, places=6)
        self.view.planePressed.emit(end[0], end[1] + 10)
        self.assertEqual(s.sketch.entities[-1]["p1"], list(end))
        # Off: nothing asked.
        s.set_auto_dims(False)
        s.set_tool("rectangle")
        self.view.planePressed.emit(300, 0)
        self.view.planePressed.emit(310, 10)
        self.assertIsNone(s.dimension_for_box())
        panel.deleteLater()

    def test_added_dimension_keeps_its_place_when_zooming(self):
        """A dimension added at one zoom stays the same distance (mm) from
        the shape at another; a rectangle's width stays outside it when
        its height changes after."""
        sk = self.sk
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.apply_dimension(40.0)                                           # width
        s.apply_dimension(20.0)                                           # height
        width = next(d for d in s.sketch.dims if d["kind"] == "width")
        gap = s._gap()
        self.assertAlmostEqual(width["standoff"], gap * sk.DIM_OFFSET_GAPS)
        before = sk.dimension_line(s.sketch, width, gap)
        after = sk.dimension_line(s.sketch, width, gap * 5)              # zoomed out 5 times
        self.assertEqual([round(v, 6) for v in before[0]], [round(v, 6) for v in after[0]])
        # Saved and read back with its place.
        again = sk.Sketch(s.sketch.plane, s.sketch.entities, s.sketch.dims)
        self.assertEqual(again.dims, s.sketch.dims)
        # Taller: the width's line follows the bottom side, still outside.
        height = s.sketch.dims.index(next(d for d in s.sketch.dims if d["kind"] == "height"))
        s.sketch.set_dimension(height, 60.0)
        line = sk.dimension_line(s.sketch, s.sketch.dims[s.sketch.dims.index(width)], gap)
        low = min(e for d in s.sketch.entities for e in (d["p1"][1], d["p2"][1]))
        self.assertAlmostEqual(line[0][1], low - width["standoff"])
        for bad in ({"standoff": -1.0}, {"standoff": True}, {"flip": "yes"}):
            with self.assertRaises(ValueError):
                __import__("cad_kernel_testpkg.constraints", fromlist=["x"]).check_dimension(s.sketch.entities, dict(width, **bad))

    def test_dimension_starts_on_the_side_tapped(self):
        """Dimension tool on a rectangle's top side: the width shows above
        it at once (it used to show below first, then jump up once
        dragged); the left side: the height on the left."""
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.sketch.add({"kind": "rect", "p1": [0, 0], "p2": [40, 20]})
        s.set_tool("dimension")
        gap = s._gap()
        self.view.planePressed.emit(20, 20)                               # the top side
        self.assertEqual(s.dim_pending["kind"], "width")
        self.assertGreater(self.sk.dimension_line(s.sketch, s.dim_pending, gap)[0][1], 20.0)
        self.view.planeReleased.emit(20, 20)
        s.cancel_dimension()
        self.view.planePressed.emit(0, 10)                                # the left side
        self.assertEqual(s.dim_pending["kind"], "height")
        self.assertLess(self.sk.dimension_line(s.sketch, s.dim_pending, gap)[0][0], 0.0)
        self.view.planeReleased.emit(0, 10)
        s.cancel_dimension()
        self.view.planePressed.emit(20, 0)                                # the bottom: below, as before
        self.assertLess(self.sk.dimension_line(s.sketch, s.dim_pending, gap)[0][1], 0.0)

    def test_trim_tap_and_drag(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.sketch.add({"kind": "rect", "p1": [0, 0], "p2": [30, 30]})
        s.sketch.add({"kind": "rect", "p1": [20, 20], "p2": [50, 40]})
        s.set_tool("trim")
        self.assertIn("trim", self.ribbon._SKETCH_TOOLS)
        # Hover: the piece that would go lights up (red in the view).
        self.view.planeMoved.emit(30, 25)
        self.assertEqual(len(self.view.trim), 1)
        self.assertEqual(self.view.open_ends, [])
        # A tap removes it: the first rectangle becomes four lines.
        self.view.planePressed.emit(30, 25)
        self.view.planeReleased.emit(30, 25)
        self.assertEqual([e["kind"] for e in s.sketch.entities], ["rect", "line", "line", "line", "line"])
        self.assertEqual(self.view.trim, [])
        # A drag across the second rectangle's two upright sides: a green
        # stroke, both light up, both go on release.
        self.view.planePressed.emit(15, 35)
        self.view.planeMoved.emit(40, 34.5)
        self.view.planeMoved.emit(60, 34)
        self.assertTrue(self.view.stroke)
        self.assertEqual(len(self.view.trim), 2)
        self.view.planeReleased.emit(60, 34)
        self.assertNotIn("rect", [e["kind"] for e in s.sketch.entities])
        self.assertEqual(self.view.stroke, [])
        # Rings round the loose ends: the top line's two, the bottom line's
        # right end, and the first square's corner the tap opened.
        self.assertEqual(len(self.view.open_ends), 4)
        # Esc during a stroke drops it; then Esc leaves Trim for Select.
        self.view.planePressed.emit(-5, -5)
        self.assertTrue(s.escape())
        self.assertEqual(s.tool, "trim")
        self.assertTrue(s.escape())
        self.assertEqual(s.tool, "select")

    def test_arc_three_ways(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("arc")
        self.assertEqual(s.arc_mode, "3point")                   # the default
        ends = None

        def arc_ends(index):
            return [tuple(round(c, 6) for c in p) for p in self.sk.arc_ends(s.sketch.entities[index])]

        # 3 points: start, end, then a point on it (the top half here).
        for p in ((-10, 0), (10, 0), (0, 10)):
            self.view.planePressed.emit(*p)
        arc = s.sketch.entities[0]
        self.assertAlmostEqual(arc["r"], 10.0)
        self.assertEqual(sorted(arc_ends(0)), [(-10.0, 0.0), (10.0, 0.0)])
        self.assertGreater(self.sk._polar(arc["c"], arc["r"], arc["a0"] + self.sk._sweep(arc) / 2)[1], 0)
        # The other way round: through a point below.
        for p in ((-10, 20), (10, 20), (0, 15)):
            self.view.planePressed.emit(*p)
        arc = s.sketch.entities[1]
        self.assertLess(self.sk._polar(arc["c"], arc["r"], arc["a0"] + self.sk._sweep(arc) / 2)[1], 20)
        # Centre: as before (centre, start, end).
        s.set_arc_mode("centre")
        for p in ((40, 0), (45, 0), (40, 5)):
            self.view.planePressed.emit(*p)
        arc = s.sketch.entities[2]
        self.assertEqual((arc["c"], arc["r"]), ([40.0, 0.0], 5.0))
        self.assertAlmostEqual(self.sk._sweep(arc), 90.0)
        # Tangent: from a line's end, it carries on along it, joined.
        s.set_tool("line")
        self.view.planePressed.emit(0, -30)
        self.view.planePressed.emit(20, -30)
        s.escape()
        s.set_tool("arc")
        s.set_arc_mode("tangent")
        self.view.planePressed.emit(25, 0)                       # no end there
        self.assertEqual(len(s.sketch.entities), 4)
        self.view.planePressed.emit(20.2, -30)                   # the line's end (snapped)
        self.view.planePressed.emit(30, -20)                     # a quarter turn left
        arc = s.sketch.entities[4]
        self.assertAlmostEqual(arc["c"][0], 20.0)
        self.assertAlmostEqual(arc["c"][1], -20.0)
        self.assertAlmostEqual(arc["r"], 10.0)
        kinds = {c["kind"] for c in s.sketch.cons if 4 in self.sk.cs.constraint_entities(c)}
        self.assertEqual(kinds, {"coincident", "tangent"})
        # Turning right: the centre is on the other side.
        self.view.planePressed.emit(20, -30)
        self.view.planePressed.emit(30, -40)
        self.assertAlmostEqual(s.sketch.entities[5]["c"][1], -40.0)
        # Straight ahead: no arc.
        self.view.planePressed.emit(20, -30)
        self.view.planePressed.emit(40, -30)
        self.assertEqual(len(s.sketch.entities), 6)
        del ends

    def test_line_circle_and_xline_ways(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        ents = s.sketch.entities
        # Midpoint line: the middle, then an end.
        s.set_tool("line")
        s.set_line_mode("midpoint")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(10, 5)
        self.assertEqual((ents[0]["p1"], ents[0]["p2"]), ([-10.0, -5.0], [10.0, 5.0]))
        # Circles: two ends of a diameter; three points on it.
        s.set_tool("circle")
        s.set_circle_mode("2point")
        self.view.planePressed.emit(30, 0)
        self.view.planePressed.emit(50, 0)
        self.assertEqual((ents[1]["c"], ents[1]["r"]), ([40.0, 0.0], 10.0))
        s.set_circle_mode("3point")
        for p in ((60, 0), (80, 0), (70, 10)):
            self.view.planePressed.emit(*p)
        self.assertAlmostEqual(ents[2]["c"][0], 70.0)
        self.assertAlmostEqual(ents[2]["c"][1], 0.0)
        self.assertAlmostEqual(ents[2]["r"], 10.0)
        # X-Lines: construction, long, never a profile.
        s.set_tool("xline")
        self.assertIn("xline", self.ribbon._SKETCH_TOOLS)
        s.set_xline_mode("horizontal")
        self.view.planePressed.emit(0, 30)
        x = ents[3]
        self.assertTrue(x["construction"])
        self.assertEqual((x["p1"][1], x["p2"][1]), (30.0, 30.0))
        self.assertGreater(math.dist(x["p1"], x["p2"]), 400)      # crosses the 200 mm part
        self.assertTrue(any(c["kind"] == "horizontal" and c["line"] == [3, "edge"] for c in s.sketch.cons))
        s.set_xline_mode("2point")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(10, 10)
        d = (ents[4]["p2"][0] - ents[4]["p1"][0], ents[4]["p2"][1] - ents[4]["p1"][1])
        self.assertAlmostEqual(d[0], d[1])                          # through both: 45 degrees
        s.set_xline_mode("perpendicular")
        self.view.planePressed.emit(5, 2.5)                         # the midpoint line
        self.view.planePressed.emit(0, -20)
        line, x = ents[0], ents[5]
        dot = (line["p2"][0] - line["p1"][0]) * (x["p2"][0] - x["p1"][0]) + \
            (line["p2"][1] - line["p1"][1]) * (x["p2"][1] - x["p1"][1])
        self.assertAlmostEqual(dot, 0.0, places=3)
        self.assertTrue(any(c["kind"] == "perpendicular" for c in s.sketch.cons))
        s.set_xline_mode("parallel")
        self.view.planePressed.emit(200, 200)                       # nothing straight there
        self.assertEqual(len(ents), 6)

    def test_mode_buttons_for_each_tool(self):
        import importlib as _il
        s = self._sketching()
        module = _il.import_module("cad_kernel_testpkg.sketch_panel")
        for tool, names in (("line", ("Line", "Midpoint line")),
                            ("rectangle", ("2-point rectangle", "Centre rectangle", "3-point rectangle")),
                            ("circle", ("Centre diameter circle", "2-point circle", "3-point circle")),
                            ("xline", ("Through two points", "Horizontal", "Vertical", "Parallel", "Perpendicular"))):
            s.set_tool(tool)
            panel = module.ViewPanel(self.plugin, self.view)
            buttons = {b.accessibleName(): b for b in panel.findChildren(QPushButton) if b.accessibleName()}
            for name in names:
                self.assertIn(name, buttons, tool)
                self.assertFalse(buttons[name].icon().isNull(), name)
            panel.deleteLater()

    def test_modify_and_pattern_tools(self):
        import importlib as _il
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.sketch.add({"kind": "circle", "c": [10, 0], "r": 2})
        s.sketch.add({"kind": "line", "p1": [0, -20], "p2": [0, 20]})
        for key in ("offset", "sketch_fillet", "mirror", "circular", "rectangular"):
            self.assertIn(key, self.ribbon._SKETCH_TOOLS)
        module = _il.import_module("cad_kernel_testpkg.sketch_panel")
        # Mirror: tap the circle, Mirror line, tap the line; a preview, OK.
        s.set_tool("mirror")
        self.view.planePressed.emit(12, 0)
        self.assertEqual(s.op["objects"], [0])
        s.set_op_pick("line")
        self.view.planePressed.emit(0, 5)
        self.assertTrue(self.view.drawn[1])                      # the orange preview
        panel = module.ViewPanel(self.plugin, self.view)
        [b for b in panel.findChildren(QPushButton) if b.text() == "OK"][0].click()
        panel.deleteLater()
        self.assertEqual(s.sketch.entities[2]["c"], [-10.0, 0.0])
        # A selection made with Select comes along; circular about the origin.
        s.set_tool("select")
        self.view.planePressed.emit(12, 0)
        self.view.planeReleased.emit(12, 0)
        s.set_tool("circular")
        self.assertEqual((s.op["objects"], s.op["pick"]), ([0], "centre"))
        self.view.planePressed.emit(0, 0)
        s.set_op_value("count", 4)
        s.apply_op()
        self.assertEqual(len(s.sketch.entities), 6)
        # Rectangular: two more along u.
        s.set_tool("rectangular")
        self.view.planePressed.emit(12, 0)
        s.set_op_value("nx", 3)
        s.set_op_value("dx", 30.0)
        s.apply_op()
        self.assertEqual([e["c"] for e in s.sketch.entities[6:]], [[40.0, 0.0], [70.0, 0.0]])
        # Offset the first circle outward.
        s.set_tool("offset")
        self.view.planePressed.emit(12, 0)
        s.set_op_value("distance", 1.0)
        s.apply_op()
        self.assertEqual(s.sketch.entities[-1]["r"], 3.0)
        # Fillet a rectangle's corner at the panel's radius.
        s.sketch.add({"kind": "rect", "p1": [100, 100], "p2": [120, 110]})
        s.set_tool("sketch_fillet")
        s.set_op_value("radius", 3.0)
        self.view.planePressed.emit(120, 110)                 # picked; OK rounds it
        self.assertEqual(s.op["corners"], [(120.0, 110.0)])
        s.apply_op()
        self.assertEqual(s.sketch.entities[-1]["kind"], "arc")
        self.assertEqual(s.sketch.entities[-1]["r"], 3.0)
        # Esc drops the picks first, then leaves the tool.
        s.set_tool("mirror")
        self.view.planePressed.emit(12, 0)
        self.assertTrue(s.escape())
        self.assertEqual((s.op["objects"], s.tool), ([], "mirror"))
        self.assertTrue(s.escape())
        self.assertEqual(s.tool, "select")

    def test_sketch_fillet_auto_pick_box_list_and_ok(self):
        import importlib as _il
        s = self._sketching()
        s.sketch.add({"kind": "rect", "p1": [0, 0], "p2": [40, 20]})
        # An L of two lines: one corner, its own shape.
        s.sketch.add({"kind": "line", "p1": [100, 0], "p2": [130, 0]})
        s.sketch.add({"kind": "line", "p1": [130, 0], "p2": [130, 30]})
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        s.set_tool("sketch_fillet")
        self.assertFalse(_button(panel, "OK").isEnabled())
        # No mode buttons and no hints: the pointer decides.
        texts = [b.text() for b in _shown(panel, QPushButton)]
        for gone in ("Corner", "Shape", "All", "Add", "Remove"):
            self.assertNotIn(gone, texts)
        self.assertNotIn("SELECT", _label_texts(panel))
        # Near a corner: that corner lights; on a side: the shape's four.
        self.view.planeMoved.emit(40, 20)
        self.assertEqual(s._corner_hover, [(40.0, 20.0)])
        self.view.planeMoved.emit(20, 0)
        self.assertEqual(len(s._corner_hover), 4)
        # Taps: a corner each; a tap again drops it.
        self.view.planePressed.emit(40, 20)
        self.view.planePressed.emit(130, 0)
        self.assertEqual(s.op["corners"], [(40.0, 20.0), (130.0, 0.0)])
        self.view.planePressed.emit(130, 0)
        self.assertEqual(s.op["corners"], [(40.0, 20.0)])
        # A side: the rectangle's four; again: all four dropped.
        self.view.planePressed.emit(20, 0)
        self.assertEqual(len(s.op["corners"]), 4)
        self.view.planePressed.emit(20, 0)
        self.assertEqual(s.op["corners"], [])
        # A box left to right (window): the corners inside it, lit while
        # dragging, added at the release.
        self.view.planePressed.emit(-50, -50)
        self.view.planeMoved.emit(45, 25)
        self.assertEqual(len(s._box_corners()), 4)
        self.view.planeReleased.emit(45, 25)
        self.assertEqual(len(s.op["corners"]), 4)
        # Over the L's first line only: a window takes nothing, a
        # crossing box (right to left) its shape's corner.
        self.view.planePressed.emit(110, -5)
        self.view.planeMoved.emit(120, 5)
        self.view.planeReleased.emit(120, 5)
        self.assertEqual(len(s.op["corners"]), 4)
        self.view.planePressed.emit(120, 5)
        self.view.planeMoved.emit(110, -5)
        self.view.planeReleased.emit(110, -5)
        self.assertEqual(len(s.op["corners"]), 5)
        self.assertIn((130.0, 0.0), s.op["corners"])
        # The list, each corner with its remove button.
        self.assertEqual(_pick_head(panel, "CORNERS").text(), "▸  5 CORNERS")
        self.assertEqual([b for b in _shown(panel, QPushButton) if b.text() == "✕"], [])
        _open_picks(panel, "CORNERS")
        removes = [b for b in _shown(panel, QPushButton) if b.text() == "✕"]
        self.assertEqual(len(removes), 5)
        removes[s.op["corners"].index((130.0, 0.0))].click()  # the L's corner
        self.assertEqual(len(s.op["corners"]), 4)
        self.assertNotIn((130.0, 0.0), s.op["corners"])
        # Still open after the refill, the remove buttons small (the old
        # list is hidden, its buttons deleted later: only the new ones show).
        removes = [b for b in _shown(panel, QPushButton) if b.text() == "✕" and b.isVisibleTo(panel)]
        self.assertEqual(len(removes), 4)
        self.assertLessEqual(removes[0].width(), 24)
        # The preview: four arcs; nothing changed before OK.
        self.assertEqual(len(s.sketch.entities), 3)
        self.assertEqual(sum(1 for e in s._corner_result().entities if e["kind"] == "arc"), 4)
        # OK beside the radius; Enter in the view does the same.
        size = _shown(panel, QDoubleSpinBox)[0]
        ok = _button(panel, "OK")
        self.assertIs(ok.parentWidget(), size.parentWidget())
        size.setValue(2.5)
        self.view.sketchEnterPressed.emit()
        arcs = [e for e in s.sketch.entities if e["kind"] == "arc"]
        self.assertEqual([a["r"] for a in arcs], [2.5] * 4)
        self.assertEqual(s.op["corners"], [])
        # One Undo step brings the rectangle back.
        self.plugin.undo()
        self.assertEqual([e["kind"] for e in s.sketch.entities], ["rect", "line", "line"])
        panel.deleteLater()

    def test_sketch_chamfer_all_or_nothing(self):
        s = self._sketching()
        s.sketch.add({"kind": "rect", "p1": [0, 0], "p2": [40, 4]})
        s.set_tool("sketch_chamfer")
        s.set_corner_mode("shape")
        self.view.planePressed.emit(0, 0)
        s.set_op_value("chamfer", 3.0)                        # too big for the 4 mm sides
        before = s.sketch.to_dict()
        s.apply_op()
        self.assertEqual(s.sketch.to_dict(), before)          # nothing changed
        self.assertEqual(len(s.op["corners"]), 4)             # the picks stay to retry
        s.set_op_value("chamfer", 1.0)
        s.apply_op()
        self.assertEqual(sum(1 for e in s.sketch.entities if e["kind"] == "line"), 8)
        with self.assertRaises(ValueError):
            s.set_corner_mode("loop")

    def test_arc_modes_in_the_panel(self):
        import importlib as _il
        s = self._sketching()
        s.set_tool("arc")
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        buttons = {b.accessibleName(): b for b in panel.findChildren(QPushButton) if b.accessibleName()}
        for name in ("3-point arc", "Centre point arc", "Tangent arc"):
            self.assertIn(name, buttons)
            self.assertFalse(buttons[name].icon().isNull())
        self.assertTrue(buttons["3-point arc"].isChecked())
        buttons["Tangent arc"].click()
        self.assertEqual(s.arc_mode, "tangent")
        panel.deleteLater()

    def test_one_selected_shape_to_construction(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("line")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 0)
        s.escape()                                                # its length box: kept as drawn
        s.escape()                                                # the chain ends
        s.escape()                                                # to Select
        self.view.planePressed.emit(20, 0)                        # tap the line
        self.view.planeReleased.emit(20, 0)
        self.assertEqual(s.selected_entities(), [0])
        import importlib as _il
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        [b for b in panel.findChildren(QPushButton) if b.text() == "Construction"][0].click()
        self.assertTrue(s.sketch.entities[0].get("construction"))
        self.view.constructionKeyPressed.emit()                   # X: back to normal
        self.assertFalse(s.sketch.entities[0].get("construction"))
        self.assertFalse(s.construction)                          # the mode untouched
        panel.deleteLater()

    def _sketching(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        return s

    def test_construction_lines_are_no_profile(self):
        s = self._sketching()
        s.set_tool("rectangle")
        self.view.constructionKeyPressed.emit()                  # X
        self.assertTrue(s.construction)
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        self.assertTrue(s.sketch.entities[0]["construction"])
        self.assertEqual(s.sketch.profiles()[0], [])             # a guide, not a profile
        self.assertTrue(self.view.construction)                  # drawn apart
        self.assertEqual(self.view.drawn[0], [])
        # Dashed: short pieces (8 px dashes, 5 px gaps at 0.05 mm/px), not
        # the rectangle's one outline.
        dashes = self.view.construction
        self.assertGreater(len(dashes), 100)
        piece = dashes[0]
        length = sum(math.dist(piece[k], piece[k + 1]) for k in range(len(piece) - 1))
        self.assertAlmostEqual(length, 8 * 0.05, places=6)
        # The rubber band is dashed too in construction mode.
        self.view.planePressed.emit(0, 30)
        self.view.planeMoved.emit(40, 30)
        self.assertGreater(len(self.view.drawn[1]), 10)
        s.cancel_entity()
        self.view.constructionKeyPressed.emit()                  # X again: normal
        self.view.planePressed.emit(50, 0)
        self.view.planePressed.emit(60, 10)
        self.assertNotIn("construction", s.sketch.entities[1])
        self.assertEqual(len(s.sketch.profiles()[0]), 1)
        with self.assertRaises(ValueError):
            self.sk.check_entity({"kind": "line", "p1": [0, 0], "p2": [1, 0], "construction": "yes"})

    def test_rectangle_modes(self):
        s = self._sketching()
        s.set_tool("rectangle")
        s.set_rect_mode("centre")
        self.view.planePressed.emit(10, 10)
        self.view.planePressed.emit(15, 13)
        self.assertEqual(s.sketch.entities[-1]["p1"], [5.0, 7.0])
        self.assertEqual(s.sketch.entities[-1]["p2"], [15.0, 13.0])
        s.set_rect_mode("3point")
        self.view.planePressed.emit(30, 0)
        self.view.planePressed.emit(40, 10)                      # a side at 45°
        self.view.planePressed.emit(36, 16)                      # the height
        lines = s.sketch.entities[-4:]
        self.assertEqual([e["kind"] for e in lines], ["line"] * 4)
        loops, _holes, open_count = s.sketch.profiles()
        self.assertEqual((len(loops), open_count), (2, 0))       # both closed
        import math
        side = math.dist(lines[1]["p1"], lines[1]["p2"])
        self.assertAlmostEqual(side, abs((36 - 30) * -10 + (16 - 0) * 10) / math.hypot(10, 10), places=6)
        n = len(s.sketch.entities)
        self.view.planePressed.emit(50, 0)
        self.view.planePressed.emit(60, 0)
        self.view.planePressed.emit(70, 0)                       # on the side's line: refused
        self.assertEqual(len(s.sketch.entities), n)

    def test_display_and_snap_options(self):
        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        self.assertEqual(len(self.view.points), 4)               # its corners
        s.set_show_points(False)
        self.assertEqual(self.view.points, [])
        s.set_snap(False)
        self.assertEqual(s._snapped(1.23, 4.56), (1.23, 4.56))
        s.set_snap(True)
        self.assertEqual(s._snapped(1.23, 4.56), (1.0, 5.0))
        s.look_at()
        self.assertEqual(self.view.looked_at, 1)
        self.assertEqual(s.sketch_name(), "Sketch1")

    def test_finish_waits_for_extrude(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.finish_sketch()                                        # as the 3D view panel does
        # No Extrude by itself: the sketch waits, shown in the Browser.
        self.assertFalse(self.extrude_tool.active)
        ready = _browser_item(panel, ("finished",))
        self.assertIn("(ready)", ready.text(0))
        view_panel = _view_panel(self.plugin, self.view)
        self.assertTrue(view_panel.isHidden())
        panel.model_ribbon.buttons["extrude"].click()            # asked for: it opens
        # In the 3D view's floating panel, not the right column.
        self.assertFalse(view_panel.isHidden())
        self.assertEqual(view_panel._title.text(), "Extrude")
        texts = _button_texts(view_panel)
        for text in ("Cancel", "OK"):
            self.assertIn(text, texts)
        # Operation, Direction and Extent Type are drop-downs (as in CAD
        # programs), Join by default.
        combos = {combo.currentText(): [combo.itemText(i) for i in range(combo.count())]
                  for combo in view_panel.findChildren(QComboBox)}
        self.assertEqual(combos["Join"], ["New Body", "Join", "Cut", "Intersect"])
        self.assertEqual(combos["One Side"], ["One Side", "Two Sides", "Symmetric"])
        self.assertEqual(combos["Distance"], ["Distance", "To Object", "All"])
        self.assertNotIn("Delete", texts)                        # a new one: nothing to delete
        self.assertNotIn("EXTRUDE", " ".join(lbl.text() for lbl in panel.findChildren(QLabel)))
        _button(view_panel, "OK").click()
        self.assertEqual(self.requested[-1][0]["distance"], 10.0)
        self.assertTrue(view_panel.isHidden())
        panel.deleteLater()

    def test_view_panel_never_squeezes_its_rows(self):
        view_panel = _view_panel(self.plugin, self.view)
        s = self._sketching()
        s.set_tool("circle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(5, 0)                        # a "Last circle" with its fields
        need = view_panel._body.sizeHint().height()
        view_panel.set_max_height(2000)
        self.assertGreaterEqual(view_panel._scroll.height(), need)   # all of it, at once
        view_panel.set_max_height(300)                           # a short 3D view: it scrolls
        self.assertLess(view_panel._scroll.height(), need)
        self.assertLessEqual(view_panel.layout().sizeHint().height(), 300 + 20)
        view_panel.deleteLater()

    def test_any_other_tool_closes_extrude(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        s = self._sketching()
        s.set_tool("circle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(5, 0)
        s.finish_sketch()
        panel.model_ribbon.buttons["extrude"].click()
        panel.model_ribbon.buttons["fillet"].click()
        self.assertFalse(self.extrude_tool.active)
        panel.model_ribbon.buttons["fillet"].click()
        panel.model_ribbon.buttons["extrude"].click()
        s.new_sketch()                                           # a sketch: closed too
        self.assertFalse(self.extrude_tool.active)
        panel.deleteLater()

    def test_ready_sketch_opens_again_on_double_tap(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        s = self._sketching()
        s.set_tool("circle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(5, 0)
        s.finish_sketch()
        panel.browser._on_double_clicked(_browser_item(panel, ("finished",)), 0)
        self.assertEqual((s.state, s.editing, len(s.sketch.entities)), ("sketching", None, 1))
        self.assertIsNone(s.finished)
        panel.deleteLater()

    def test_no_features_list_beside_the_browser(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        texts = [b.text() for b in panel.findChildren(QPushButton) if b.isVisibleTo(panel)]
        self.assertNotIn("Edit", texts)
        self.assertNotIn("Delete", texts)
        self.assertFalse(hasattr(panel, "_features_card"))
        panel.deleteLater()

    def test_selection_esc_and_new_sketch_here(self):
        s = self.sketcher
        self.view.set_selection(("edge", 2))
        self.assertTrue(s.escape())                              # Esc clears it
        self.assertIsNone(self.view.selection())
        self.assertFalse(s.escape())
        self.view.set_selection(("face", 0))                     # a flat face
        s.new_sketch()
        self.assertEqual(s.state, "sketching")                   # straight on it
        self.assertIsNone(self.view.selection())
        s.cancel()
        self.view.set_selection(("plane", "XZ"))
        s.new_sketch()
        self.assertEqual((s.state, s.sketch.plane["normal"]), ("sketching", [0.0, -1.0, 0.0]))
        s.cancel()
        self.view.set_selection(("face", 1))                     # curved: pick as usual
        s.new_sketch()
        self.assertEqual(s.state, "picking")

    def test_view_panel_follows_the_state(self):
        import importlib as _il
        panel_module = _il.import_module("cad_kernel_testpkg.sketch_panel")
        panel = panel_module.ViewPanel(self.plugin, self.view)
        self.assertFalse(panel.isVisibleTo(self.view) and not panel.isHidden())
        self.assertTrue(panel.isHidden())                        # nothing to show
        s = self._sketching()
        self.assertFalse(panel.isHidden())
        self.assertEqual(panel._title.text(), "Sketch1")
        s.set_tool("rectangle")
        texts = [b.text() or b.accessibleName() for b in panel.findChildren(QPushButton)]
        for text in ("2-point rectangle", "Centre rectangle", "3-point rectangle", "Normal", "Construction",
                     "Finish Sketch", "Look At"):
            self.assertIn(text, texts)
        boxes = {b.text(): b for b in panel.findChildren(QCheckBox)}
        boxes["Construction mode (X)"].setChecked(True)
        self.assertTrue(s.construction)
        s.cancel()
        self.assertTrue(panel.isHidden())
        self.view.set_selection(("edge", 0))
        self.assertFalse(panel.isHidden())
        labels = " ".join(label.text() for label in panel.findChildren(QLabel))
        self.assertIn("Length 40.000 mm", labels)
        panel._toggle_fold()
        self.assertTrue(panel._scroll.isHidden())
        panel.deleteLater()

    def test_browser_tree(self):
        import importlib as _il
        browser_module = _il.import_module("cad_kernel_testpkg.browser")
        edited = []
        browser = browser_module.Browser(self.plugin, on_edit=edited.append)
        root = browser.tree.topLevelItem(0)
        names = [root.child(i).text(0) for i in range(root.childCount())]
        self.assertEqual(names, ["Origin", "Bodies", "Sketches", "Features"])
        origin, _bodies, sketches, _features = (root.child(i) for i in range(4))
        self.assertEqual(sketches.childCount(), 0)
        # Tap XZ: selected in the 3D view.
        browser._on_clicked(origin.child(1), 0)
        self.assertEqual(self.view.selection(), ("plane", "XZ"))
        self.view.clear_selection()
        # The eyes: a tap on Origin's hides the planes, again shows them.
        browser._on_clicked(origin, 1)
        self.assertFalse(self.view.origin_visible)
        origin = browser.tree.topLevelItem(0).child(0)
        self.assertFalse(origin.data(1, self.ribbon.Qt.UserRole))
        browser._on_clicked(origin, 1)
        self.assertTrue(self.view.origin_visible)
        # A sketch being drawn shows "(editing)", then becomes Sketch1.
        s = self._sketching()
        sketches = browser.tree.topLevelItem(0).child(2)
        self.assertEqual(sketches.child(0).text(0), "Sketch1 (editing)")
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.finish_sketch()
        s.extrude(10.0, "join")
        self.feed.publish(dict(self.feed.latest(), model3d=self.requested[-1]))
        root = browser.tree.topLevelItem(0)
        self.assertEqual(root.child(1).child(0).text(0), "Body1")
        sketches, features = root.child(2), root.child(3)
        self.assertEqual(sketches.child(0).text(0), "Sketch1")
        self.assertEqual(features.child(0).text(0), "Extrude1")
        self.assertIn("Extrude · Join · 10 mm", features.child(0).toolTip(0))
        browser._on_double_clicked(features.child(0), 0)          # the feature's card
        self.assertEqual(edited, [0])
        # Sketches hidden at first; the eye draws Sketch1 in the view.
        self.assertFalse(getattr(self.view, "shown_sketches", []))
        browser._on_clicked(sketches.child(0), 1)
        self.assertEqual(len(self.view.shown_sketches), 1)        # its rectangle
        sketches = browser.tree.topLevelItem(0).child(2)
        browser._on_clicked(sketches, 1)                          # the folder's eye: all off
        self.assertEqual(self.view.shown_sketches, [])
        sketches = browser.tree.topLevelItem(0).child(2)
        browser._on_double_clicked(sketches.child(0), 0)          # edit it
        self.assertEqual((s.state, s.editing), ("sketching", 0))
        self.assertEqual(browser.tree.topLevelItem(0).child(2).child(0).text(0), "Sketch1 (editing)")
        self.assertEqual(s.sketch_name(), "Sketch1")
        s.cancel()
        browser.deleteLater()

    def test_box_selection_window_and_crossing(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("line")
        for u, v in ((0, 0), (10, 0), (10, 0)):                  # 0: a line
            self.view.planePressed.emit(u, v)
        s.set_tool("circle")
        self.view.planePressed.emit(20, 0)                       # 1: a circle, r 3
        self.view.planePressed.emit(23, 0)
        s.set_tool("rectangle")
        self.view.planePressed.emit(30, -2)                      # 2: a rectangle
        self.view.planePressed.emit(40, 2)
        s.set_tool("select")
        # Left to right: only what is wholly inside (the line and circle).
        self.view.planePressed.emit(-1, -5)
        self.view.planeMoved.emit(35, 5)
        self.assertEqual(len(self.view.box_drawn[0]), 1)          # a solid outline
        self.assertFalse(self.view.box_drawn[2])                  # a window
        self.assertEqual(len(self.view.hover), 2)                 # what it would take, lit
        self.view.planeReleased.emit(35, 5)
        self.assertEqual(s.selected, ("entities", [0, 1]))
        self.assertEqual(s.selected_entities(), [0, 1])
        self.assertIsNone(self.view.box_drawn)
        self.assertEqual(len(self.view.selected), 2)
        # Right to left: all it touches (the circle and the rectangle).
        self.view.planePressed.emit(35, 5)
        self.view.planeMoved.emit(18, -5)
        self.assertTrue(self.view.box_drawn[2])                   # crossing: dashed
        self.assertGreater(len(self.view.box_drawn[0]), 4)
        self.view.planeReleased.emit(18, -5)
        self.assertEqual(s.selected, ("entities", [1, 2]))
        # The panel: how many, Delete, Normal | Construction for them all.
        import importlib as _il
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        texts = [b.text() for b in panel.findChildren(QPushButton)]
        self.assertIn("Delete", texts)
        [b for b in panel.findChildren(QPushButton) if b.text() == "Construction"][0].click()
        self.assertTrue(all(s.sketch.entities[i].get("construction") for i in (1, 2)))
        self.assertNotIn("construction", s.sketch.entities[0])
        # A tap on empty space (no drag) clears; a tap on a shape selects one.
        self.view.planePressed.emit(60, 60)
        self.view.planeReleased.emit(60, 60)
        self.assertIsNone(s.selected)
        self.view.planePressed.emit(5, 0.05)
        self.view.planeReleased.emit(5, 0.05)
        self.assertEqual(s.selected, ("entity", 0))
        # A box of one shape selects it as a tap does; Backspace deletes a box selection.
        self.view.planePressed.emit(15, -5)
        self.view.planeMoved.emit(26, 5)
        self.view.planeReleased.emit(26, 5)
        self.assertEqual(s.selected, ("entity", 1))
        self.view.planePressed.emit(45, 5)
        self.view.planeMoved.emit(-5, -5)
        self.view.planeReleased.emit(-5, -5)
        self.view.sketchDeletePressed.emit()
        self.assertEqual(s.sketch.entities, [])
        panel.deleteLater()

    def test_constraint_tool_taps_badges_and_delete(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("line")
        for u, v in ((0, 0), (20, 5), (20, 5)):                # a slanted line, the chain ended
            self.view.planePressed.emit(u, v)
        for u, v in ((30, 0), (50, 0), (50, 0)):               # a level one: horizontal on its own
            self.view.planePressed.emit(u, v)
        self.assertEqual(s.sketch.cons, [{"kind": "horizontal", "line": [1, "edge"]}])
        # The panel lists the kinds once the tool is on (the ribbon's Constraint).
        import importlib as _il
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        model_panel = self.ribbon.CadModelPanel(self.plugin)
        self.assertTrue(model_panel.sketch_ribbon.buttons["constraint"].isEnabled())
        model_panel.sketch_ribbon.buttons["constraint"].click()
        self.assertEqual(s.tool, "constraint")
        self.assertTrue(model_panel.sketch_ribbon.buttons["constraint"].isChecked())
        from PySide6.QtWidgets import QToolButton
        kinds = {b.text(): b for b in panel.findChildren(QToolButton)}
        for name in ("Coincident", "Horizontal", "Parallel", "Perpendicular", "Tangent", "Symmetric", "Fix"):
            self.assertIn(name, kinds)
        kinds["Parallel"].click()
        self.assertEqual(s.con_kind, "parallel")
        # Parallel: the level line first (it stays), then the slanted one.
        self.view.planePressed.emit(40, 0.05)
        self.assertEqual(len(s.con_picks), 1)
        self.assertTrue(self.view.selected)                    # the pick is lit
        self.view.planePressed.emit(10, 2.5)
        self.assertEqual(s.con_picks, [])
        self.assertEqual(s.sketch.cons[-1], {"kind": "parallel", "a": [1, "edge"], "b": [0, "edge"]})
        line = s.sketch.entities[0]
        self.assertAlmostEqual(line["p1"][1], line["p2"][1], places=5)
        self.assertEqual([round(c, 6) for c in s.sketch.entities[1]["p1"]], [30.0, 0.0])   # stays
        self.assertTrue(self.view.badges)                      # drawn
        # A tap on a badge selects the constraint; Backspace deletes it.
        marks = self.sk.constraint_marks(s.sketch, s._badge())
        index, _kind, centre = [m for m in marks if m[1] == "parallel"][0]
        self.view.planePressed.emit(*centre)
        self.assertEqual(s.selected, ("con", index))
        self.assertEqual(s.selected_constraint(), index)
        self.assertTrue(any(state == "selected" for _lines, state in self.view.badges))
        self.view.sketchDeletePressed.emit()
        self.assertEqual([c["kind"] for c in s.sketch.cons], ["horizontal"])
        # A wrong pick says why and keeps the picks so far.
        s.set_constraint_kind("concentric")
        self.view.planePressed.emit(40, 0.05)
        self.assertEqual(s.con_picks, [])
        # Hidden badges can't be tapped.
        s.set_show_cons(False)
        self.assertEqual(self.view.badges, [])

    def test_select_drag_edit_delete(self):
        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.set_tool("line")
        self.view.planePressed.emit(60, 0)
        self.view.planePressed.emit(80, 0)
        self.view.planePressed.emit(80, 0)                         # end the chain
        s.set_tool("select")
        # Drag the rectangle's top-right corner: its two sides follow.
        self.view.planePressed.emit(40.1, 19.9)
        self.assertEqual(s.selected, ("point", [0, "c2"]))
        self.view.planeMoved.emit(50, 30)
        self.view.planeReleased.emit(50, 30)
        self.assertEqual(s.sketch.entities[0]["p1"], [0, 0])
        self.assertEqual(s.sketch.entities[0]["p2"], [50.0, 30.0])
        # A line's end: drawn level, it has a horizontal constraint, so it
        # stays level; without it, the end follows the pointer.
        self.assertIn({"kind": "horizontal", "line": [1, "edge"]}, s.sketch.cons)
        self.view.planePressed.emit(80, 0)
        self.view.planeMoved.emit(80, 12)
        self.view.planeReleased.emit(80, 12)
        line = s.sketch.entities[1]
        self.assertAlmostEqual(line["p2"][1], line["p1"][1], places=5)     # moved up whole, level
        s.sketch.replace(1, {"kind": "line", "p1": [60, 0], "p2": [80, 0]})
        s.sketch.remove_constraint(s.sketch.cons.index({"kind": "horizontal", "line": [1, "edge"]}))
        self.view.planePressed.emit(80, 0)
        self.view.planeMoved.emit(80, 12)
        self.view.planeReleased.emit(80, 12)
        self.assertEqual([round(c, 6) for c in s.sketch.entities[1]["p2"]], [80.0, 12.0])
        # A tap on the rectangle's side: the shape, its values in the panel.
        import importlib as _il
        panel = _il.import_module("cad_kernel_testpkg.sketch_panel").ViewPanel(self.plugin, self.view)
        self.view.planePressed.emit(25, 0.1)
        self.assertEqual(s.selected, ("entity", 0))
        texts = [b.text() for b in panel.findChildren(QPushButton)]
        self.assertIn("Delete", texts)
        self.assertEqual(len(self.view.selected), 1)              # drawn in the selection colour
        self.assertEqual(self.view.drawn[1], [])                  # not as the orange rubber band
        self.assertTrue(s.escape())                               # Esc: deselect
        self.assertIsNone(s.selected)
        self.view.planePressed.emit(25, 0.1)
        s.delete_selected()
        self.assertEqual([e["kind"] for e in s.sketch.entities], ["line"])
        panel.deleteLater()

    def test_gizmo_renderer_without_get_renderer(self):
        """Debian's VTK 9.3 has no vtkOrientationMarkerWidget.GetRenderer:
        the gizmo's renderer is found in the render window by its marker
        (else its planes were hidden on the Pi)."""
        import importlib as _il
        view_module = _il.import_module("cad_kernel_testpkg.view")

        class Props:
            def __init__(self, items):
                self.items = items

            def IsItemPresent(self, item):
                return item in self.items

        class Renderer:
            def __init__(self, *items):
                self.props = Props(items)

            def GetViewProps(self):
                return self.props

        class Renderers:
            def __init__(self, *items):
                self.items, self.at = list(items), 0

            def InitTraversal(self):
                self.at = 0

            def GetNumberOfItems(self):
                return len(self.items)

            def GetNextItem(self):
                self.at += 1
                return self.items[self.at - 1]

        marker = object()
        main, other, gizmo = Renderer(marker), Renderer(), Renderer(marker)
        window = type("Window", (), {"GetRenderers": lambda _s: Renderers(main, other, gizmo)})()
        widget = type("Widget", (), {"GetOrientationMarker": lambda _s: marker})()
        self.assertIs(view_module.CadView._marker_renderer(widget, window, main), gizmo)
        empty = type("Window", (), {"GetRenderers": lambda _s: Renderers(main, other)})()
        self.assertIsNone(view_module.CadView._marker_renderer(widget, empty, main))
        own = type("Widget", (), {"GetRenderer": lambda _s: other})()
        self.assertIs(view_module.CadView._marker_renderer(own, window, main), other)

    def test_overlays_follow_the_panel_colour(self):
        """The Panel Colour (Settings > Theme > 3D View Panels): the view bar, the
        status line and the floating panel take the look, at once on a
        save, and the theme's back after; the Orbit / Pan / Zoom column
        too."""
        import importlib as _il

        from cnc_ui import design_view_config as config
        from cnc_ui.theme import CAD_PANEL_LOOKS, PANEL_BG

        view_module = _il.import_module("cad_kernel_testpkg.view")
        with mock.patch.object(config, "load", return_value=dict(config.DEFAULTS, panel_look="gray")):
            view = view_module.CadView()
        gray = CAD_PANEL_LOOKS["gray"]["panel_bg"]
        self.assertIn(gray, view._view_bar.styleSheet())
        self.assertIn(gray, view._status.styleSheet())
        # The Orbit / Pan / Zoom buttons too (Settings > Design > Viewport),
        # with no panel behind the column.
        self.assertIn(CAD_PANEL_LOOKS["gray"]["button_bg"], view._nav_buttons["Orbit"].styleSheet())
        self.assertIn("transparent", view._nav_bar.styleSheet())
        self.assertNotIn(gray, view._nav_bar.styleSheet())
        view.set_status("Building", warning=True)                # set again: still the look
        self.assertIn(gray, view._status.styleSheet())
        floating = QLabel("panel")
        floating.setStyleSheet(f"background-color: {PANEL_BG};")
        view.add_overlay(floating)
        view._on_design_view(dict(config.DEFAULTS, panel_look="white"))
        self.assertIn(CAD_PANEL_LOOKS["white"]["panel_bg"], floating.styleSheet())
        view._on_design_view(dict(config.DEFAULTS, panel_look="theme"))   # back to the theme's
        self.assertNotIn(CAD_PANEL_LOOKS["gray"]["button_bg"], view._nav_buttons["Orbit"].styleSheet())
        self.assertIn(PANEL_BG, floating.styleSheet())

    def test_sketch_right_click_and_digits_in_the_view(self):
        """The 3D view while sketching: a right click without moving gives
        sketchRightClicked (a right drag doesn't: it zooms); a digit goes
        out as sketchValueTyped only while a value box is open."""
        import importlib as _il

        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QKeyEvent, QMouseEvent

        view = _il.import_module("cad_kernel_testpkg.view").CadView()
        if view._style is None:
            view._style = mock.Mock()       # set when VTK starts, not offscreen
        view._input_mode = "sketch"
        clicks, typed = [], []
        view.sketchRightClicked.connect(lambda: clicks.append(1))
        view.sketchValueTyped.connect(typed.append)

        def mouse(kind, x):
            return QMouseEvent(kind, QPointF(x, 10), QPointF(x, 10), Qt.RightButton,
                               Qt.RightButton if kind == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier)
        for kind, x in ((QEvent.MouseButtonPress, 10), (QEvent.MouseButtonRelease, 12)):
            view.eventFilter(view._vtk, mouse(kind, x))
        self.assertEqual(clicks, [1])
        for kind, x in ((QEvent.MouseButtonPress, 10), (QEvent.MouseButtonRelease, 80)):
            view.eventFilter(view._vtk, mouse(kind, x))
        self.assertEqual(clicks, [1])                     # a drag: no click
        key = QKeyEvent(QEvent.KeyPress, Qt.Key_5, Qt.NoModifier, "5")
        self.assertFalse(view.eventFilter(view._vtk, key))     # no box: not taken
        view.value_box_hook = lambda: True
        self.assertTrue(view.eventFilter(view._vtk, key))
        self.assertEqual(typed, ["5"])

    def test_perspective_double_tap_frames_the_part_and_origin(self):
        """No Fit / Reset buttons; a double tap on Perspective frames the
        part together with the origin planes (fit_all)."""
        import importlib as _il

        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent

        view_module = _il.import_module("cad_kernel_testpkg.view")
        view = view_module.CadView()
        self.assertNotIn("Fit", view._nav_icon_buttons)
        self.assertNotIn("Reset", view._nav_icon_buttons)
        button = view._view_buttons["Perspective"]
        centre = QPointF(5, 5)
        event = QMouseEvent(QEvent.MouseButtonDblClick, centre, button.mapToGlobal(centre),
                            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        with mock.patch.object(view, "fit_all") as fit_all:
            QApplication.sendEvent(button, event)
        fit_all.assert_called_once_with()
        view._bounds = (40.0, 90.0, 10.0, 30.0, 0.0, 12.0)
        with mock.patch.object(view, "fit") as fit:
            view.fit_all()
        box = fit.call_args.args[0]
        self.assertEqual(box[0], 0.0)                     # the origin
        self.assertEqual(box[1], max(90.0, view_module._PLANE_SIZE))
        self.assertEqual(box[4], 0.0)

    def test_panel_sits_on_the_right_edge_centred(self):
        import importlib as _il
        view_module = _il.import_module("cad_kernel_testpkg.view")
        view = view_module.CadView()
        view.resize(900, 800)
        box = QWidget()
        box.setFixedSize(280, 300)
        view.add_overlay(box)
        self.assertEqual((box.x(), box.y()), (900 - 280 - 8, (800 - 300) // 2))
        view.deleteLater()

    def test_grid_follows_the_zoom(self):
        """The grid fills the view: its cell steps with the zoom (1, 2, 5 x
        10^n), it isn't counted for the near plane (a near plane close to
        the eye let the part's back edges show through), and the far plane
        reaches it."""
        import importlib as _il
        module = _il.import_module("cad_kernel_testpkg.view")
        self.assertEqual([module.grid_cell(x) for x in (0.01, 0.7, 1.0, 1.4, 3, 7, 30, 1e9)],
                         [0.1, 1.0, 1.0, 2.0, 5.0, 10.0, 50.0, 10000.0])
        import vtk
        # A plain renderer (a QVTK window can't start offscreen here), wired
        # as CadView.initialize wires its own.
        view = module.CadView()
        renderer = vtk.vtkRenderer()
        view._renderer = renderer
        cube = vtk.vtkCubeSource()
        cube.SetBounds(0, 40, 0, 20, 0, 10)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(cube.GetOutputPort())
        part = vtk.vtkActor()
        part.SetMapper(mapper)
        renderer.AddActor(part)
        camera = renderer.GetActiveCamera()
        camera.AddObserver("ModifiedEvent", view._on_camera_moved)
        renderer.AddObserver(vtk.vtkCommand.ResetCameraClippingRangeEvent, view._reach_grid)
        camera.SetFocalPoint(20, 10, 5)
        camera.SetPosition(20, -90, 105)
        view._build_grid()
        near_cell = view._grid_key[0]
        camera.SetPosition(20, -1990, 2005)                   # zoomed out: a bigger cell
        self.assertGreater(view._grid_key[0], near_cell)
        grid = view._grid_actors[0]
        self.assertFalse(grid.GetUseBounds())
        renderer.ResetCameraClippingRange()
        near, far = camera.GetClippingRange()
        # From the part (not the eye), down to the ground the view shows.
        self.assertGreater(near, camera.GetDistance() * 0.3)
        self.assertLessEqual(near, module.grid_near(camera, renderer.GetTiledAspectRatio(), -0.05))
        # Looking at the empty origin from close by: the ground in front of
        # it (the view's bottom edge) isn't cut off.
        renderer.RemoveActor(part)
        tiny = vtk.vtkActor()
        tiny.SetMapper(mapper)
        tiny.SetScale(0.01)
        renderer.AddActor(tiny)
        camera.SetFocalPoint(0, 0, 0)
        camera.SetPosition(0, -300, 120)
        renderer.ResetCameraClippingRange()
        ground = module.grid_near(camera, renderer.GetTiledAspectRatio(), -0.05)
        self.assertLess(ground, camera.GetDistance())
        self.assertLessEqual(camera.GetClippingRange()[0], ground)
        self.assertGreaterEqual(far, camera.GetDistance() + view._grid_half)
        view._renderer = None
        view.deleteLater()

    def test_sketch_colour_and_halo(self):
        """A sketch's lines in Settings' Sketch Colour over a halo, what is
        selected over both; a new colour recolours what is shown."""
        import importlib as _il

        from cnc_ui import design_view_config as config
        from cnc_ui.theme import CAD_SKETCH_COLORS, CAD_SKETCH_SELECTED_COLOR, cad_sketch_halo

        view = _il.import_module("cad_kernel_testpkg.view").CadView()
        view._on_design_view(config.DEFAULTS)
        line = [(0.0, 0.0, 0.0), (40.0, 0.0, 0.0)]
        view.set_sketch_drawing([line], [], [], points=[line[0]], selected=[line], selected_points=[line[0]],
                                hover=[line])
        view.set_finished_sketch([line], [], [])

        def color(key):
            return QColor.fromRgbF(*view._actors[key].GetProperty().GetColor()).name()

        def units(key):
            factor, value = _il.import_module("vtkmodules.vtkCommonCore").reference(0.0), None
            value = _il.import_module("vtkmodules.vtkCommonCore").reference(0.0)
            view._actors[key].GetMapper().GetRelativeCoincidentTopologyLineOffsetParameters(factor, value)
            return float(value)
        for name in ("auto", "yellow", "dark"):
            view._on_design_view(dict(config.DEFAULTS, sketch_color=name))
            wanted = CAD_SKETCH_COLORS[name]
            for key in ("sketch", "sketch_points", "finished_sketch"):
                self.assertEqual(color(key), wanted)
                self.assertEqual(color(key + "_halo"), cad_sketch_halo(wanted))
        # Thicker, as it is shown, and for what is drawn after.
        before = view._actors["sketch"]
        view._on_design_view(dict(config.DEFAULTS, sketch_line_px=3.0))
        self.assertIs(view._actors["sketch"], before)
        self.assertEqual(before.GetProperty().GetLineWidth(), 3.0)
        self.assertEqual(view._actors["sketch_points"].GetProperty().GetPointSize(), 9.0)
        view.set_shown_sketches([line])
        self.assertEqual(view._actors["browser_sketches"].GetProperty().GetLineWidth(), 2.5)
        view.set_shown_sketches([])
        self.assertEqual(color("sketch_selected"), CAD_SKETCH_SELECTED_COLOR)
        self.assertGreater(units("sketch_halo"), units("sketch"))
        self.assertGreater(units("sketch"), units("sketch_selected"))
        self.assertGreater(units("sketch"), units("sketch_hover"))
        view.set_finished_sketch([], [], [])
        self.assertNotIn("finished_sketch_halo", view._actors)
        view.end_sketch()
        self.assertFalse([key for key in view._actors if key.startswith("sketch")])

    def test_cut_preview_is_a_light_red_block(self):
        import importlib as _il
        from cnc_ui.theme import CAD_CUT_PREVIEW_COLOR

        view = _il.import_module("cad_kernel_testpkg.view").CadView()
        ring = [(0.0, 0.0, 10.0), (40.0, 0.0, 10.0), (40.0, 20.0, 10.0), (0.0, 20.0, 10.0)]
        view.set_finished_sketch([ring], [], [(ring, False)])
        view.set_cut_preview([(ring, False)], (0.0, 0.0, 1.0), -5.0)
        # The blue fill hides under the red block (no purple), and comes back.
        self.assertFalse(view._actors["finished_fill"].GetVisibility())
        actor = view._actors["cut_preview"]
        bounds = actor.GetMapper().GetInput().GetBounds()
        self.assertEqual([round(b, 6) for b in bounds], [0.0, 40.0, 0.0, 20.0, 5.0, 10.0])
        self.assertEqual(QColor.fromRgbF(*actor.GetProperty().GetColor()).name(), CAD_CUT_PREVIEW_COLOR)
        view.set_cut_preview([], None, 0.0)
        self.assertIsNone(view._actors.get("cut_preview"))
        self.assertTrue(view._actors["finished_fill"].GetVisibility())
        view.deleteLater()

    def test_drag_arrow(self):
        """A press on the arrow and a drag along it: arrowMoved with the
        new value (to 0.1 mm); a press elsewhere is left to VTK (orbit)."""
        import importlib as _il

        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent

        class TopView:
            """Looking straight down: display (x, y) is world (x, y)."""

            def __init__(self):
                self.point = (0.0, 0.0, 0.0)

            def SetDisplayPoint(self, x, y, depth):
                self.point = (x, y, 100.0 - 200.0 * depth)

            def DisplayToWorld(self):
                pass

            def GetWorldPoint(self):
                return (*self.point, 1.0)

            def SetWorldPoint(self, x, y, z, w):
                self.point = (x, y, z)

            def WorldToDisplay(self):
                pass

            def GetDisplayPoint(self):
                return (self.point[0], self.point[1], 0.0)

            def AddActor(self, actor):
                pass

            def RemoveActor(self, actor):
                pass

        view = _il.import_module("cad_kernel_testpkg.view").CadView()
        view._renderer = TopView()
        view._display = lambda pos: (pos.x(), pos.y())
        view._render = lambda: None
        moved = []
        view.arrowMoved.connect(lambda key, value: moved.append((key, value)))
        view.set_drag_arrow("extrude", (0, 0, 0), (1, 0, 0), 10.0, 5.0)    # from x = 10 to 15

        def event(kind, x, y, buttons=Qt.LeftButton):
            return QMouseEvent(kind, QPointF(x, y), QPointF(x, y), Qt.LeftButton, buttons, Qt.NoModifier)

        self.assertFalse(view._arrow_event(QEvent.MouseButtonPress, event(QEvent.MouseButtonPress, 60, 40)))
        self.assertTrue(view._arrow_event(QEvent.MouseButtonPress, event(QEvent.MouseButtonPress, 12, 1)))
        self.assertTrue(view._arrow_event(QEvent.MouseMove, event(QEvent.MouseMove, 20.04, 3)))
        self.assertEqual(moved, [("extrude", 18.0)])           # grabbed 2 mm in, dragged 8 mm
        self.assertTrue(view._arrow_event(QEvent.MouseButtonRelease, event(QEvent.MouseButtonRelease, 20, 3)))
        self.assertFalse(view._arrow_event(QEvent.MouseMove, event(QEvent.MouseMove, 30, 3)))   # released
        # A second arrow, the other way: a press on it drags that one.
        view.set_drag_arrow("extrude2", (0, 0, 0), (-1, 0, 0), 10.0, 5.0, color="#ffb347")   # x = -10 to -15
        self.assertTrue(view._arrow_event(QEvent.MouseButtonPress, event(QEvent.MouseButtonPress, -12, 1)))
        self.assertTrue(view._arrow_event(QEvent.MouseMove, event(QEvent.MouseMove, -14, 1)))
        self.assertEqual(moved[-1], ("extrude2", 12.0))
        view._arrow_event(QEvent.MouseButtonRelease, event(QEvent.MouseButtonRelease, -14, 1))
        self.assertIn("drag_arrow:extrude2", view._actors)
        view.set_drag_arrow("extrude2")                                     # that one only
        self.assertNotIn("drag_arrow:extrude2", view._actors)
        self.assertIn("drag_arrow:extrude", view._actors)
        view.set_drag_arrow(None)
        self.assertIsNone(view._arrow)
        self.assertNotIn("drag_arrow:extrude", view._actors)
        view.deleteLater()

    def test_one_body_hidden(self):
        """The Browser hides one body: only its triangles and edges go, a
        pick on what is left still finds the right face, and a cut block
        can start behind the sketch (two sides)."""
        import importlib as _il

        import numpy as np

        view = _il.import_module("cad_kernel_testpkg.view").CadView()
        points = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [5, 0, 0], [6, 0, 0], [5, 1, 0]], dtype=float)
        triangles = np.array([[0, 1, 2], [3, 4, 5]])
        lines = [np.array([[0, 0, 0], [1, 0, 0]]), np.array([[5, 0, 0], [6, 0, 0]])]
        view.set_face_ids(np.array([0, 1]))
        view.set_bodies(np.array([0, 1]), np.array([0, 1]))
        view.show_model(points, triangles, lines)

        def drawn(key):
            return view._actors[key].GetMapper().GetInput()

        self.assertEqual(drawn("part").GetNumberOfCells(), 2)
        view.set_hidden_bodies([0])
        self.assertEqual(drawn("part").GetNumberOfCells(), 1)
        self.assertEqual(drawn("edges").GetNumberOfCells(), 1)
        self.assertEqual(view._face_of_cell(0), 1)                   # body 1's face
        self.assertEqual(set(view._edge_of_point), {1})              # body 0's edge can't be picked
        view.set_hidden_bodies([])
        self.assertEqual(drawn("part").GetNumberOfCells(), 2)
        ring = [(0.0, 0.0, 10.0), (4.0, 0.0, 10.0), (4.0, 2.0, 10.0), (0.0, 2.0, 10.0)]
        view.set_cut_preview([(ring, False)], (0.0, 0.0, 1.0), -15.0, 5.0)
        bounds = view._actors["cut_preview"].GetMapper().GetInput().GetBounds()
        self.assertEqual([round(b, 6) for b in bounds[4:]], [0.0, 15.0])    # 5 above to 10 below
        view.deleteLater()

    def test_sketch_redraw_builds_only_what_changed(self):
        # A pointer move redraws the sketch; only the actors whose shapes
        # changed are built again (the rest kept as they are), and one
        # render is queued for the frame.
        import importlib as _il
        view = _il.import_module("cad_kernel_testpkg.view").CadView()
        lines = [[(0, 0, 0), (10, 0, 0)]]
        view.set_sketch_drawing(lines, [[(0, 0, 0), (1, 1, 0)]], [])
        outline, band = view._actors["sketch"], view._actors["sketch_preview"]
        view.set_sketch_drawing([list(line) for line in lines], [[(0, 0, 0), (2, 1, 0)]], [])
        self.assertIs(view._actors["sketch"], outline)                # same shapes: kept
        self.assertIsNot(view._actors["sketch_preview"], band)        # moved: built again
        view.set_sketch_drawing(lines, [], [])
        self.assertNotIn("sketch_preview", view._actors)              # gone
        self.assertTrue(view._render_timer.isActive())                # one render queued
        view.end_sketch()
        self.assertEqual(view._drawn_inputs, {})
        view.deleteLater()

    def test_remove_renumbers_dimensions(self):
        plane = self.sk.plane_basis((0, 0, 0), (0, 0, 1))
        sketch = self.sk.Sketch(plane, [
            {"kind": "line", "p1": [0, 0], "p2": [10, 0]},
            {"kind": "line", "p1": [0, 5], "p2": [10, 5]},
            {"kind": "line", "p1": [0, 9], "p2": [20, 9]}],
            [{"kind": "length", "entity": 0, "value": 10.0}, {"kind": "length", "entity": 2, "value": 20.0},
             {"kind": "distance", "a": [1, "p1"], "b": [2, "p1"], "axis": "vertical", "value": 4.0}])
        sketch.remove(0)
        self.assertEqual(len(sketch.entities), 2)
        self.assertEqual([d["kind"] for d in sketch.dims], ["length", "distance"])
        self.assertEqual(sketch.dims[0]["entity"], 1)
        self.assertEqual((sketch.dims[1]["a"][0], sketch.dims[1]["b"][0]), (0, 1))
        arc = {"kind": "arc", "c": [0, 0], "r": 5.0, "a0": 0.0, "a1": 90.0}
        moved = self.sk.moved_point(arc, "p2", (0, -3))
        self.assertAlmostEqual(moved["a1"], -90.0)
        self.assertEqual(moved["r"], 5.0)                         # the radius stays

    def test_finished_sketch_stays_in_the_view(self):
        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        self.assertEqual(self.view.finished, ([], [], []))       # while sketching: the live drawing
        s.finish_sketch()
        lines, _guides, fills = self.view.finished
        self.assertEqual(len(lines), 1)                           # the rectangle, still shown
        self.assertEqual(len(fills), 1)                           # and filled
        s.extrude(10.0, "join")
        self.assertEqual(self.view.finished, ([], [], []))       # extruded: gone

    def test_dimension_tool_taps(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        self.assertTrue(self.view.fills)                         # the closed rectangle is filled
        panel = self.ribbon.CadModelPanel(self.plugin)
        vp = _view_panel(self.plugin, self.view)
        panel.sketch_ribbon.buttons["dimension"].click()
        self.assertEqual(s.tool, "dimension")
        self.view.planePressed.emit(20, 0.2)                     # on the bottom side: its width
        popup = vp.dim_popup
        self.assertTrue(s.dim_placing)                           # follows the pointer until let go:
        self.assertTrue(popup.isHidden())                        # no box yet
        self.view.planeReleased.emit(20, 0.2)
        self.assertFalse(s.dim_placing)
        # The dimension's value: in the box by it on the 3D view; the
        # floating panel names it.
        # nothing about it in the panel (it stays short).
        self.assertNotIn("DIMENSION", _label_texts(vp))
        self.assertFalse(popup.isHidden())
        self.assertIs(popup.parentWidget(), self.view)
        self.assertEqual(_button_texts(popup), [])               # only the value: keys, or the panel's buttons
        self.assertIs(vp._dim_value, popup.value_box)
        self.assertAlmostEqual(vp._dim_value.value(), 40.0)
        vp._dim_value.setValue(55.0)
        vp._apply_dimension()
        self.assertAlmostEqual(s.sketch.entities[0]["p2"][0], 55.0, places=6)
        self.assertAlmostEqual(s.sketch.entities[0]["p2"][1], 20.0, places=6)
        self.assertEqual(len(self.view.dims), 1)
        _lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], s._gap())
        self.view.planePressed.emit(*text)                       # its text: selected
        self.view.planeReleased.emit(*text)
        self.assertEqual(s.selected, ("dim", 0))
        self.assertIsNone(s.dim_index)
        self.view.sketchDoubleClicked.emit(*text)                # double tap: change it
        self.assertEqual(s.dim_index, 0)
        self.assertNotIn("Delete", _button_texts(vp))           # Backspace, or select it: its row
        vp._dim_value.setValue(60.0)
        vp._apply_dimension()
        self.assertAlmostEqual(s.sketch.entities[0]["p2"][0], 60.0, places=5)
        _lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], s._gap())  # it moved
        self.view.planePressed.emit(*text)
        self.view.planeReleased.emit(*text)
        self.view.sketchDeletePressed.emit()                     # Backspace: the selected one goes
        self.assertEqual(s.sketch.dims, [])
        self.assertTrue(popup.isHidden())
        self.view.planePressed.emit(0, 0)                        # two corners: a distance
        self.view.planeReleased.emit(0, 0)
        self.view.planePressed.emit(60, 20)
        self.view.planeReleased.emit(60, 20)
        self.assertEqual(s.dim_pending["kind"], "distance")
        _button(popup, "Horiz.").click()
        vp._dim_value.setValue(45.0)
        vp._apply_dimension()
        self.assertAlmostEqual(s.sketch.entities[0]["p2"][0], 45.0, places=5)

    def _boxed_with_width(self):
        """A sketch with a 40 x 20 rectangle and its width dimensioned."""
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.set_tool("dimension")
        self.view.planePressed.emit(20, 0.2)
        s.apply_dimension(40.0)
        return s

    def test_drag_a_dimension_to_place_it(self):
        s = self._boxed_with_width()
        gap = s._gap()
        lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], gap)
        self.assertLess(text[1], 0)                               # below the rectangle
        s.set_tool("select")
        self.view.planePressed.emit(*text)                        # its text: selected
        self.assertEqual(s.selected, ("dim", 0))
        self.assertEqual(s.selected_dimension(), 0)
        self.assertEqual(self.view.dims[0][3], "selected")
        self.view.planeMoved.emit(20, -15)                        # dragged further down
        self.view.planeReleased.emit(20, -15)
        self.assertAlmostEqual(s.sketch.dims[0]["offset"], -25.0)   # from the rectangle's middle (v 10)
        lines, _text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], gap)
        self.assertAlmostEqual(lines[2][0][1], -15.0)             # the dimension line follows
        self.assertEqual(s.sketch.entities[0]["p2"], [40.0, 20.0])  # the shape doesn't move
        # Kept with the sketch (Edit Sketch brings it back where it was).
        feature = self.sk.extrude_feature(s.sketch, 5.0, "join")
        self.assertAlmostEqual(feature["dims"][0]["offset"], -25.0)
        again = self.sk.Sketch(feature["plane"], feature["sketch"], feature["dims"])
        self.assertAlmostEqual(again.dims[0]["offset"], -25.0)
        # A tap that wobbles a little doesn't move it.
        _lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], gap)
        self.view.planePressed.emit(*text)
        self.view.planeMoved.emit(text[0] + gap * 0.2, text[1])
        self.view.planeReleased.emit(text[0] + gap * 0.2, text[1])
        self.assertAlmostEqual(s.sketch.dims[0]["offset"], -25.0)
        # Dragged above the rectangle: measured on its top side now.
        lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], gap)
        self.view.planePressed.emit(*text)
        self.view.planeMoved.emit(20, 32)
        self.view.planeReleased.emit(20, 32)
        lines, _text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], gap)
        self.assertAlmostEqual(lines[0][0][1], 20.0 + gap * 0.5)          # from the top side
        self.assertAlmostEqual(self.sk.dimension_line(s.sketch, s.sketch.dims[0], gap)[0][1], 32.0)
        # Delete with the selection.
        self.view.planePressed.emit(*self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], gap)[1])
        self.view.planeReleased.emit(20, 32)
        s.delete_selected()
        self.assertEqual(s.sketch.dims, [])

    def test_double_tap_opens_the_value_box(self):
        s = self._boxed_with_width()
        vp = _view_panel(self.plugin, self.view)
        self.assertTrue(vp.dim_popup.isHidden())
        _lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], s._gap())
        s.set_tool("line")
        self.view.sketchDoubleClicked.emit(20, 10)               # not on a dimension: nothing
        self.assertIsNone(s.dim_index)
        self.view.planePressed.emit(*text)                        # Line: a press on its text draws nothing
        self.view.planeReleased.emit(*text)
        self.assertEqual(len(s.sketch.entities), 1)
        self.view.sketchDoubleClicked.emit(*text)
        self.assertEqual(s.dim_index, 0)
        popup = vp.dim_popup
        self.assertFalse(popup.isHidden())
        self.assertNotIn("Change width", _label_texts(popup))     # the value alone
        self.assertEqual(popup.value_box.accessibleName(), "Change width")
        self.assertEqual(self.view.dims[0][3], "edit")            # orange while typed
        popup.value_box.setValue(50.0)
        popup.value_box.lineEdit().returnPressed.emit()           # Enter: OK
        self.assertAlmostEqual(s.sketch.entities[0]["p2"][0], 50.0, places=5)
        self.assertTrue(popup.isHidden())
        # Esc in the box: cancelled, nothing changes.
        self.view.sketchDoubleClicked.emit(*self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], s._gap())[1])
        popup.value_box.setValue(70.0)
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtCore import QEvent as _QEvent
        popup.keyPressEvent(QKeyEvent(_QEvent.KeyPress, _Qt.Key_Escape, _Qt.NoModifier))
        self.assertIsNone(s.dim_index)
        self.assertAlmostEqual(s.sketch.entities[0]["p2"][0], 50.0, places=5)
        # Select's Change Value opens it too.
        s.set_tool("select")
        _lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], s._gap())
        self.view.planePressed.emit(*text)
        self.view.planeReleased.emit(*text)
        _button(vp, "Change Value").click()
        self.assertEqual(s.dim_index, 0)
        vp.deleteLater()

    def test_new_dimension_can_be_dragged_before_ok(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("circle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(10, 0)
        s.set_tool("dimension")
        self.view.planePressed.emit(10, 0.1)                      # its diameter, waiting for the value
        self.assertEqual(s.dim_pending["kind"], "diameter")
        _lines, text = self.sk.dimension_graphics(s.sketch, s.dim_pending, s._gap())
        self.view.planePressed.emit(*text)
        self.view.planeMoved.emit(0, 30)                          # the leader turns to straight up
        self.view.planeReleased.emit(0, 30)
        self.assertAlmostEqual(s.dim_pending["angle"], 90.0)
        s.apply_dimension(16.0)
        self.assertAlmostEqual(s.sketch.dims[0]["angle"], 90.0)
        self.assertAlmostEqual(s.sketch.entities[0]["r"], 8.0)

    def test_place_a_new_dimension_then_type_it(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        vp = _view_panel(self.plugin, self.view)
        s.set_tool("dimension")
        self.view.planePressed.emit(20, 0.2)                      # press the bottom side
        self.view.planeMoved.emit(20, -12)                        # drag the dimension out
        self.assertTrue(vp.dim_popup.isHidden())                  # still placing
        self.assertAlmostEqual(s.dim_pending["offset"], -22.0)   # from the middle (v 10): line at -12
        self.view.planeReleased.emit(20, -12)                     # let go: placed, the box opens
        self.assertFalse(vp.dim_popup.isHidden())
        vp._dim_value.setValue(50.0)
        self.view.sketchEnterPressed.emit()                       # Enter in the view: applied
        self.assertAlmostEqual(s.sketch.entities[0]["p2"][0], 50.0, places=5)
        self.assertAlmostEqual(s.sketch.dims[0]["offset"], -22.0)
        self.assertTrue(vp.dim_popup.isHidden())
        vp.deleteLater()

    def test_hover_lights_up_what_is_under_the_pointer(self):
        s = self._boxed_with_width()
        s.set_tool("select")
        self.view.planeMoved.emit(25, 20.1)                       # over the top side
        self.assertEqual(s.hover, ("entity", 0))
        self.assertEqual(len(self.view.hover), 1)
        self.view.planeMoved.emit(40, 20)                         # over a corner
        self.assertEqual(s.hover[0], "point")
        self.assertEqual(len(self.view.hover_points), 1)
        self.assertEqual(self.view.hover, [])
        _lines, text = self.sk.dimension_graphics(s.sketch, s.sketch.dims[0], s._gap())
        self.view.planeMoved.emit(*text)                          # over the dimension's text
        self.assertEqual(s.hover, ("dim", 0))
        self.assertEqual(self.view.dims[0][3], "hover")
        self.view.planeMoved.emit(200, 200)                       # over nothing
        self.assertIsNone(s.hover)
        self.assertEqual((self.view.hover, self.view.hover_points), ([], []))
        # The line tool lights up only a dimension's text (what a press takes).
        s.set_tool("line")
        self.view.planeMoved.emit(25, 20.1)
        self.assertIsNone(s.hover)
        self.view.planeMoved.emit(*text)
        self.assertEqual(s.hover, ("dim", 0))

    def test_backspace_deletes_the_selected_shape(self):
        s = self._boxed_with_width()
        s.set_tool("select")
        self.view.planePressed.emit(25, 20.1)
        self.view.planeReleased.emit(25, 20.1)
        self.assertEqual(s.selected, ("entity", 0))
        self.view.sketchDeletePressed.emit()
        self.assertEqual(s.sketch.entities, [])

    def test_selected_point_in_its_own_colour(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("line")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(30, 0)
        s.set_tool("select")
        self.view.planePressed.emit(30, 0)
        self.view.planeReleased.emit(30, 0)
        self.assertEqual(s.selected, ("point", [0, "p2"]))
        self.assertEqual(len(self.view.selected_points), 1)
        self.assertEqual(self.view.drawn[2], [])                  # no snap cross for it any more

    def test_edit_a_features_sketch_and_values(self):
        s = self.sketcher
        s.new_sketch()
        self.view.facePicked.emit(0)
        s.set_tool("circle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(10, 0)
        s.finish_sketch()
        s.extrude(5.0, "join")
        self.feed.publish(dict(self.feed.latest(), model3d=self.requested[-1]))
        panel = self.ribbon.CadModelPanel(self.plugin)
        view_panel = _view_panel(self.plugin, self.view)
        panel.browser._on_double_clicked(_browser_item(panel, ("feature", 0)), 0)   # edit it
        self.assertEqual((self.extrude_tool.active, self.extrude_tool.editing), (True, 0))
        self.assertEqual(view_panel._title.text(), "Edit Extrude1")
        for text in ("Edit Sketch", "Delete", "Cancel", "OK"):
            self.assertIn(text, _button_texts(view_panel))
        self.assertAlmostEqual(self.extrude_tool.values["distance"], 5.0)
        self.extrude_tool.set_value("distance", 8.0)
        _button(view_panel, "OK").click()
        self.assertEqual(self.requested[-1][0]["distance"], 8.0)
        self.feed.publish(dict(self.feed.latest(), model3d=self.requested[-1]))
        panel.browser._on_double_clicked(_browser_item(panel, ("feature", 0)), 0)
        _button(view_panel, "Edit Sketch").click()               # back into its sketch
        self.assertEqual((s.state, s.editing), ("sketching", 0))
        s.set_tool("dimension")
        self.view.planePressed.emit(10, 0.1)                     # on the circle: its diameter
        self.view.planeReleased.emit(10, 0.1)
        view_panel._dim_value.setValue(30.0)
        view_panel._apply_dimension()
        s.finish_sketch()
        self.assertFalse(self.extrude_tool.active)                # its feature updated, no new extrude
        feature = self.requested[-1][0]
        self.assertEqual(len(self.requested[-1]), 1)             # replaced, not added
        self.assertEqual(feature["distance"], 8.0)               # its values kept
        self.assertAlmostEqual(feature["loops"][0][0][2], 15.0)  # the new radius
        self.assertEqual(feature["dims"][0]["kind"], "diameter")

    def test_edit_a_fillet_size(self):
        self.feed.publish(dict(self.feed.latest(), model3d=[
            {"type": "fillet", "size": 2.0, "edges": [[100.0, 0.0, 10.0]]}]))
        panel = self.ribbon.CadModelPanel(self.plugin)
        vp = _view_panel(self.plugin, self.view)
        panel.browser._on_double_clicked(_browser_item(panel, ("feature", 0)), 0)
        self.assertEqual(vp._title.text(), "Edit Fillet1")
        self.assertIn("Delete", _button_texts(vp))
        self.assertEqual(self.drafts[-1], [{"type": "fillet", "size": 2.0, "edges": [[100.0, 0.0, 10.0]]}])
        _shown(vp, QDoubleSpinBox)[0].setValue(4.0)
        self.assertEqual(self.drafts[-1], [{"type": "fillet", "size": 4.0, "edges": [[100.0, 0.0, 10.0]]}])
        _button(vp, "OK").click()
        self.assertEqual(self.requested[-1], [{"type": "fillet", "size": 4.0, "edges": [[100.0, 0.0, 10.0]]}])
        self.assertIsNone(self.drafts[-1])

    def test_delete_from_the_edit_card(self):
        fillet = {"type": "fillet", "size": 2.0, "edges": [[100.0, 0.0, 10.0]]}
        chamfer = {"type": "chamfer", "size": 1.0, "edges": [[0.0, 0.0, 10.0]]}
        self.feed.publish(dict(self.feed.latest(), model3d=[fillet, chamfer]))
        panel = self.ribbon.CadModelPanel(self.plugin)
        vp = _view_panel(self.plugin, self.view)
        panel.browser._on_double_clicked(_browser_item(panel, ("feature", 1)), 0)
        _button(vp, "Delete").click()
        self.assertEqual(self.requested[-1], [fillet])          # only the chamfer went
        self.assertTrue(vp.isHidden())                          # the edit ended
        self.assertIsNone(self.edge_tool.editing)
        self.assertIsNone(self.drafts[-1])
        panel.deleteLater()

    def test_spline_tool(self):
        """Spline: click its points; the first again closes it (a profile),
        the last twice ends it open; another tool keeps a started one."""
        s = self._sketching()
        s.set_tool("spline")
        for p in ((0, 0), (20, -5), (30, 15), (5, 20), (0, 0)):
            self.view.planePressed.emit(*p)
        closed = s.sketch.entities[-1]
        self.assertEqual((closed["kind"], closed.get("closed"), len(closed["pts"])), ("spline", True, 4))
        self.assertEqual(len(s.sketch.profiles()[0]), 1)
        for p in ((50, 0), (60, 10), (70, 0), (70, 0)):
            self.view.planePressed.emit(*p)
        open_ = s.sketch.entities[-1]
        self.assertEqual((open_["kind"], open_.get("closed", False), len(open_["pts"])), ("spline", False, 3))
        for p in ((80, 0), (90, 5)):
            self.view.planePressed.emit(*p)
        s.set_tool("line")
        self.assertEqual(s.sketch.entities[-1]["pts"], [[80.0, 0.0], [90.0, 5.0]])
        self.assertEqual(len(s.sketch.entities), 3)

    def test_project_tool(self):
        """Project: the part's edges (and other sketches' shapes) seen on
        the sketch plane; a tap adds the one under it, recognised (line,
        circle, arc, else a spline) and fixed."""
        import numpy as np

        ops = importlib.import_module("cad_kernel_testpkg.sketch_ops")
        plane = self.sk.plane_basis((0, 0, 10), (0, 0, 1))
        straight = ops.curve_entity([(0, 0), (5, 0), (10, 0)])
        self.assertEqual((straight["kind"], straight["p2"]), ("line", [10.0, 0.0]))
        ring = [(5 * math.cos(t), 5 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 49)]
        circle = ops.curve_entity(ring)
        self.assertEqual(circle["kind"], "circle")
        self.assertAlmostEqual(circle["r"], 5.0, places=6)
        half = ops.curve_entity(ring[:25])
        self.assertEqual((half["kind"], round(half["a0"]) % 360, round(half["a1"]) % 360), ("arc", 0, 180))
        # A circle seen at a slant (an ellipse): a closed spline.
        ellipse = ops.curve_entity([(10 * math.cos(t), 4 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 49)])
        self.assertEqual((ellipse["kind"], ellipse.get("closed")), ("spline", True))
        # In the sketcher: an edge of the part 10 mm below the sketch plane.
        self.view.model_edges = lambda: [np.array([[0.0, 0.0, 0.0], [40.0, 0.0, 0.0]]),
                                         np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 10.0]])]  # seen end on: left out
        s = self.sketcher
        s.new_sketch()
        s.choose_plane("XY")
        s.set_tool("project")
        self.view.planeMoved.emit(20.0, 0.3)
        self.assertIsNotNone(s._project_hover)
        self.view.planePressed.emit(20.0, 0.3)
        line = s.sketch.entities[-1]
        self.assertEqual((line["kind"], line["p1"], line["p2"]), ("line", [0.0, 0.0], [40.0, 0.0]))
        self.assertEqual(s.sketch.cons[-1]["kind"], "fix")
        self.view.planePressed.emit(20.0, 30.0)                  # nothing there
        self.assertEqual(len(s.sketch.entities), 1)
        self.assertEqual(len(ops.project_curves(plane, self.view.model_edges())), 1)
        s.cancel()
        # A rectangle inside a circle (other sketches' shapes, as in a
        # part's sketches): a tap inside the rectangle takes its four
        # sides, between the two the circle, on an edge that edge.
        self.view.model_edges = lambda: []
        other = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        other.add({"kind": "circle", "c": [0, 0], "r": 30})
        other.add({"kind": "rect", "p1": [-15, -8], "p2": [15, 8]})
        model3d = [self.sk.extrude_feature(other, 5, "join")]
        self.feed.publish(dict(_design(), model3d=model3d))
        s.new_sketch()
        s.choose_plane("XY")
        s.set_tool("project")
        self.view.planeMoved.emit(2.0, 1.0)
        self.assertEqual(len(s._project_hover), 4)               # the rectangle's four sides lit up
        self.view.planePressed.emit(2.0, 1.0)
        self.assertEqual([e["kind"] for e in s.sketch.entities], ["line"] * 4)
        corners = sorted({tuple(round(c, 6) for c in e[k]) for e in s.sketch.entities for k in ("p1", "p2")})
        self.assertEqual(corners, [(-15.0, -8.0), (-15.0, 8.0), (15.0, -8.0), (15.0, 8.0)])
        self.view.planePressed.emit(0.0, 20.0)                   # inside the circle only
        self.assertEqual(s.sketch.entities[-1]["kind"], "circle")
        self.view.planePressed.emit(15.0, 0.1)                   # on the rectangle's right side
        self.assertEqual(s.sketch.entities[-1]["kind"], "line")
        self.assertEqual(len(s.sketch.entities), 6)

    def test_offset_plane(self):
        """Offset Plane: picked at the axes, offset, saved; listed under
        Construction (not Features); New Sketch and To Object use it; the
        arrow drag sets its distance; Extrude has an arrow too."""
        plane_tool = importlib.import_module("cad_kernel_testpkg.plane_tool")
        tool = plane_tool.PlaneTool(self.plugin)
        self.plugin.plane_tool = tool
        panel = self.ribbon.CadModelPanel(self.plugin)
        view_panel = _view_panel(self.plugin, self.view)
        panel.model_ribbon.buttons["offset_plane"].click()
        self.assertTrue(tool.active)
        self.assertTrue(self.view.planes_wanted)                 # the planes at the axes to pick
        self.assertEqual(view_panel._title.text(), "Offset Plane")
        self.view.selectionChanged.emit(("plane", "XY"))         # a tap on XY
        self.assertEqual(tool.ref["label"], "XY")
        self.assertFalse(self.view.planes_wanted)
        tool.set_distance(25.0)
        self.assertEqual(self.view.plane_preview, ([0.0, 0.0, 25.0], [0.0, 0.0, 1.0]))
        self.assertEqual(self.view.arrow[0], "plane")
        view_panel._on_arrow("plane", 30.0)                       # dragged
        self.assertEqual(tool.distance, 30.0)
        _button(view_panel, "OK").click()
        feature = self.requested[-1][-1]
        self.assertEqual((feature["type"], feature["name"], feature["origin"]), ("plane", "Plane1", [0.0, 0.0, 30.0]))
        self.feed.publish(dict(_design(), model3d=self.requested[-1]))
        # Under Construction, not Features; drawn in the view as C0.
        self.assertIsNotNone(_browser_item(panel, ("feature", 0)))
        self.assertEqual(self.view.cplanes, [("C0", [0.0, 0.0, 30.0], [0.0, 0.0, 1.0])])
        features = [item for item in panel.browser.tree.findItems("Features", Qt.MatchExactly | Qt.MatchRecursive)]
        self.assertEqual(features[0].childCount(), 0)
        # A sketch on it.
        self.sketcher.new_sketch()
        self.view.planeChosen.emit("C0")
        self.assertEqual(self.sketcher.sketch.plane["origin"], [0.0, 0.0, 30.0])
        self.sketcher.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(10, 10)
        self.sketcher.finish_sketch()
        # Extrude: an arrow on the profile; dragged, the distance follows.
        self.extrude_tool.open_new()
        key, base, direction, value = self.view.arrow
        self.assertEqual((key, [round(c, 6) for c in base], direction, value),
                         ("extrude", [5.0, 5.0, 30.0], [0.0, 0.0, 1.0], 10.0))
        view_panel._on_arrow("extrude", 14.5)
        self.assertEqual(self.extrude_tool.values["distance"], 14.5)
        # To Object can take the plane.
        self.extrude_tool.set_value("extent", "to")
        self.assertIsNone(self.view.arrow)                       # no distance: no arrow
        self.assertTrue(self.extrude_tool.pick_target(("plane", "C0")))
        self.assertEqual(self.extrude_tool.values["to"]["origin"], [0.0, 0.0, 30.0])
        self.extrude_tool.cancel()
        # Edited from the Browser: its distance again.
        panel.edit_feature(0)
        self.assertEqual((tool.editing, tool.distance, tool.ref["label"]), (0, 30.0, "XY"))
        tool.cancel()
        view_panel.deleteLater()
        panel.deleteLater()

    def test_two_sides_in_two_colours(self):
        """Two Sides / Symmetric: the dots by the distances in the sides'
        colours; the part solid (no block over it) until an arrow is
        dragged; a cut: each side's whole block in its colour (side 1 the
        way it goes, side 2 the other); one side cut: its red block."""
        from cnc_ui.theme import CAD_SIDE_ONE_COLOR, CAD_SIDE_ONE_SOLID_COLOR, CAD_SIDE_TWO_COLOR, CAD_SIDE_TWO_SOLID_COLOR

        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.finish_sketch()
        panel = _view_panel(self.plugin, self.view)
        self.extrude_tool.open_new()
        self.assertEqual(self.view.sides, [])                     # one side: the preview part, solid
        self.assertEqual(self.view.solids, [(10.0, 0.0, CAD_SIDE_ONE_SOLID_COLOR)])   # the new extrude, solid blue
        self.extrude_tool.set_value("direction", "two")
        self.extrude_tool.set_value("distance", 24.5)
        self.assertEqual(self.view.sides, [])                     # Join: nothing see-through
        self.assertEqual(self.view.solids, [(24.5, 0.0, CAD_SIDE_ONE_SOLID_COLOR), (-10.0, 0.0, CAD_SIDE_TWO_SOLID_COLOR)])
        labels = " ".join(lbl.text() for lbl in panel.findChildren(QLabel))
        self.assertIn(CAD_SIDE_ONE_COLOR, labels)
        self.assertIn(CAD_SIDE_TWO_COLOR, labels)
        self.extrude_tool.set_value("direction", "symmetric")
        self.assertEqual(self.view.sides, [])
        self.assertEqual(self.view.solids, [(24.5, 0.0, CAD_SIDE_ONE_SOLID_COLOR), (-24.5, 0.0, CAD_SIDE_TWO_SOLID_COLOR)])
        self.extrude_tool.set_value("mode", "intersect")
        self.assertEqual(self.view.solids, [])                    # it would hide the result
        self.extrude_tool.set_value("mode", "cut")                # into the part: side 1 against the normal
        self.assertEqual(self.view.sides[0], (-24.5, 0.0, CAD_SIDE_ONE_COLOR))
        self.assertEqual(self.view.cut[0], [])                    # no single red block then
        self.assertEqual(self.view.solids, [])
        self.extrude_tool.set_value("direction", "one")
        self.assertEqual(self.view.sides, [])
        self.assertTrue(self.view.cut[0])                          # one side cut: the red block again
        self.extrude_tool.cancel()
        self.assertEqual((self.view.sides, self.view.solids), ([], []))
        panel.deleteLater()

    def test_side_two_arrow(self):
        """Two Sides: a second arrow, the other way in side two's colour,
        drags Distance 2; Symmetric: either arrow drags the one distance
        and the other follows; One Side: one arrow, and while it is
        dragged growth is see-through blue and shorter just shortens the
        solid block (the white part shows what goes), the preview part
        built again on release only; the form's field follows in place."""
        from cnc_ui.theme import (
            CAD_SIDE_ONE_COLOR,
            CAD_SIDE_ONE_SOLID_COLOR,
            CAD_SIDE_TWO_COLOR,
            CAD_SIDE_TWO_SOLID_COLOR,
        )

        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.finish_sketch()
        panel = _view_panel(self.plugin, self.view)
        self.extrude_tool.open_new()
        self.assertEqual(list(self.view.arrows), ["extrude"])
        builds = len(self.drafts)
        panel._on_arrow("extrude", 22.0)                          # built at 10: 10 to 22 new
        self.assertEqual(self.view.sides, [(12.0, 10.0, CAD_SIDE_ONE_COLOR)])
        self.assertEqual(self.view.solids, [(10.0, 0.0, CAD_SIDE_ONE_SOLID_COLOR)])   # as built, while dragged
        refreshes = []
        self.extrude_tool.changed.connect(lambda: refreshes.append(1))
        panel._on_arrow("extrude", 6.0)                           # shorter: the blue ends at 6
        self.assertEqual(self.view.sides, [])
        self.assertEqual(self.view.solids, [(6.0, 0.0, CAD_SIDE_ONE_SOLID_COLOR)])
        self.assertEqual(panel._distance_spin.value(), 6.0)      # the field, in place
        self.assertEqual(refreshes, [])                          # the form not made again
        self.assertEqual(len(self.drafts), builds)                # no build while dragged
        panel._on_arrow_released("extrude")
        self.assertEqual(refreshes, [1])
        self.assertEqual(len(self.drafts), builds + 1)
        self.assertEqual(self.drafts[-1][-1]["distance"], 6.0)
        self.assertEqual(self.view.sides, [])                     # nothing see-through again
        self.assertEqual(self.view.solids, [(6.0, 0.0, CAD_SIDE_ONE_SOLID_COLOR)])
        panel._on_arrow("extrude", 22.0)
        self.assertEqual(self.view.sides, [(16.0, 6.0, CAD_SIDE_ONE_COLOR)])
        panel._on_arrow_released("extrude")
        self.extrude_tool.set_value("direction", "two")
        key, base, direction, value, color = self.view.arrows["extrude2"]
        self.assertEqual((direction, value, color), ([-0.0, -0.0, -1.0], 10.0, CAD_SIDE_TWO_COLOR))
        self.assertEqual(base, self.view.arrows["extrude"][1])
        self.assertEqual(self.view.sides, [])                     # solid until dragged
        panel._on_arrow("extrude2", 6.5)                           # side 2 built at 10: 6.5 to 10 goes
        self.assertEqual((self.extrude_tool.values["distance"], self.extrude_tool.values["distance2"]), (22.0, 6.5))
        self.assertEqual(self.view.sides, [])
        self.assertEqual(self.view.solids[-1], (-6.5, 0.0, CAD_SIDE_TWO_SOLID_COLOR))
        panel._on_arrow("extrude2", 14.0)                          # longer: 10 to 14 in side 2's colour
        self.assertEqual(self.view.sides, [(-4.0, -10.0, CAD_SIDE_TWO_COLOR)])
        panel._on_arrow_released("extrude2")
        self.assertEqual(self.view.sides, [])
        self.extrude_tool.set_value("direction", "symmetric")
        panel._on_arrow("extrude2", 25.0)                           # built at 22 both ways: 3 more each side
        self.assertEqual(self.view.sides, [(3.0, 22.0, CAD_SIDE_ONE_COLOR), (-3.0, -22.0, CAD_SIDE_TWO_COLOR)])
        panel._on_arrow_released("extrude2")
        panel._on_arrow("extrude2", 15.0)
        self.assertEqual(self.extrude_tool.values["distance"], 15.0)
        self.assertEqual((self.view.arrows["extrude"][3], self.view.arrows["extrude2"][3]), (15.0, 15.0))
        panel._on_arrow("extrude", 12.0)
        self.assertEqual(self.view.arrows["extrude2"][3], 12.0)
        self.extrude_tool.set_value("direction", "one")
        self.assertEqual(list(self.view.arrows), ["extrude"])
        self.extrude_tool.cancel()
        self.assertEqual(self.view.arrows, {})
        panel.deleteLater()

    def test_extrude_names_survive_an_edit(self):
        """A New Body's Body Name and the extrude's Name stay when the
        extrude is edited again (the body went back to Body2)."""
        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.finish_sketch()
        panel = _view_panel(self.plugin, self.view)
        self.extrude_tool.open_new()
        self.extrude_tool.set_value("mode", "new")
        # Typed in the panel's fields (editingFinished).
        fields = {f.placeholderText(): f for f in panel.findChildren(QLineEdit)}
        fields["Named automatically"].setText("cir")
        fields["Named automatically"].editingFinished.emit()
        fields["Extrude1"].setText("myExtrude")
        fields["Extrude1"].editingFinished.emit()
        _button(panel, "OK").click()
        feature = self.requested[-1][0]
        self.assertEqual((feature["name"], feature["body"]), ("myExtrude", "cir"))
        self.feed.publish(dict(_design(), model3d=self.requested[-1]))
        self.extrude_tool.edit(0)
        panel = _view_panel(self.plugin, self.view)
        self.extrude_tool.set_value("distance", 7.0)
        _button(panel, "OK").click()
        feature = self.requested[-1][0]
        self.assertEqual((feature["name"], feature["body"], feature["distance"]), ("myExtrude", "cir", 7.0))
        panel.deleteLater()

    def test_extrude_is_previewed_before_ok(self):
        panel = self.ribbon.CadModelPanel(self.plugin)
        s = self._sketching()
        s.set_tool("rectangle")
        self.view.planePressed.emit(0, 0)
        self.view.planePressed.emit(40, 20)
        s.finish_sketch()
        panel.model_ribbon.buttons["extrude"].click()
        draft = self.drafts[-1]
        self.assertEqual(len(draft), 1)
        self.assertEqual((draft[0]["type"], draft[0]["distance"]), ("extrude", 10.0))
        self.extrude_tool.set_value("distance", 25.0)            # the preview follows
        self.assertEqual(self.drafts[-1][0]["distance"], 25.0)
        self.plugin.design_view = lambda: self.view
        self.extrude_tool.set_value("mode", "cut")
        self.assertEqual(self.drafts[-1][0]["mode"], "cut")
        # A cut: the light red block it removes, from the sketch plane into
        # the part (against the normal), as deep as the cut.
        rings, normal, length, _start = self.view.cut
        self.assertEqual(len(rings), 1)
        self.assertEqual(length, -25.0)
        self.extrude_tool.set_value("flip", True)
        self.assertEqual(self.view.cut[2], 25.0)
        self.extrude_tool.set_value("through", True)             # the part's size
        self.assertEqual(self.view.cut[2], 300.0)
        self.extrude_tool.set_value("mode", "join")              # a join: none
        self.assertEqual(self.view.cut[0], [])
        self.extrude_tool.set_value("mode", "cut")
        self.assertEqual(self.requested, [])                     # nothing saved
        self.extrude_tool.cancel()
        self.assertEqual(self.view.cut[0], [])                   # gone with the form
        self.assertIsNone(self.drafts[-1])                       # the saved part again
        self.assertEqual(self.requested, [])
        panel.deleteLater()

    def test_eye_suppresses_a_feature(self):
        fillet = {"type": "fillet", "size": 2.0, "edges": [[100.0, 0.0, 10.0]]}
        self.feed.publish(dict(self.feed.latest(), model3d=[fillet]))
        panel = self.ribbon.CadModelPanel(self.plugin)
        item = _browser_item(panel, ("feature", 0))
        self.assertTrue(item.data(1, Qt.UserRole))               # shown: an open eye
        panel.browser._on_clicked(item, 1)
        self.assertEqual(self.requested[-1], [dict(fillet, hidden=True)])
        self.feed.publish(dict(self.feed.latest(), model3d=self.requested[-1]))
        item = _browser_item(panel, ("feature", 0))
        self.assertFalse(item.data(1, Qt.UserRole))
        self.assertIn("suppressed", item.toolTip(0))
        panel.browser._on_clicked(item, 1)                       # and back
        self.assertEqual(self.requested[-1], [fillet])
        panel.deleteLater()

    def test_edge_tool_needs_a_part(self):
        self.plugin.edge_mids = None
        self.assertFalse(self.edge_tool.start("fillet"))
        self.assertIsNone(self.edge_tool.kind)
        with self.assertRaisesRegex(ValueError, "Fillet or Chamfer"):
            self.edge_tool.apply(1.0)


@unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
class CamReadKernelTest(unittest.TestCase):
    """ncCam's read_step through the real kernel, and the app's checks."""

    def test_ring_and_refusals(self):
        import numpy as np

        from cnc_ui.nccam import kernel_mesh, model

        fixtures = ROOT / "tests" / "fixtures" / "nccam"
        kernel = client.CadKernel(python=_kernel_python())
        try:
            reply = kernel.request("read_step", path=str(fixtures / "ring-chamfers.step"))
            for bad in (ROOT / "tool.tbl", fixtures / "missing.step"):
                with self.subTest(bad=bad.name), self.assertRaises(client.CadKernelError):
                    kernel.request("read_step", path=str(bad))
        finally:
            kernel.close()
        mesh = kernel_mesh.mesh_from_reply(reply, "ring")
        kinds = sorted(f.kind for f in mesh.faces)
        self.assertEqual(kinds, ["cone", "cone", "cylinder", "cylinder", "plane", "plane", "plane"])
        part = model.orient(mesh)
        np.testing.assert_allclose(part.size, (38.47, 38.46, 10.0), atol=0.02)
        features = model.analyze(part)
        # The kernel's exact cones: 45.000°, 2 mm and 1 mm.
        self.assertEqual(sorted(c.size for c in features.chamfers), [1.0, 2.0])
        for c in features.chamfers:
            self.assertAlmostEqual(c.angle, 45.0, places=2)
        holes = [f for f in mesh.faces if f.kind == "cylinder" and not f.outward]
        self.assertEqual(len(holes), 1)


@unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
class ExtrudeKernelTest(unittest.TestCase):
    """The sketcher's features through the real kernel: exact volumes."""

    def test_join_and_cut_volumes(self):
        import math

        sk = _package()[0]
        plane = sk.plane_basis(TOP["origin"], TOP["normal"])
        block = sk.Sketch(plane)
        block.add({"kind": "rect", "p1": [-10, -10], "p2": [10, 10]})
        ring = sk.Sketch(sk.plane_basis([150.0, 50.0, 10.0], [0, 0, 1]))
        ring.add({"kind": "circle", "c": [0, 0], "r": 10})
        ring.add({"kind": "circle", "c": [0, 0], "r": 5})
        design = d.Design(base3d="design")      # on the 2D plate
        design.model3d = [sk.extrude_feature(block, 15, "join"), sk.extrude_feature(ring, 4, "cut")]
        kernel = client.CadKernel(python=_kernel_python())
        try:
            reply = kernel.build(d.to_dict(d.from_dict(d.to_dict(design))))
        finally:
            kernel.close()
        expected = 200 * 100 * 10 + 20 * 20 * 15 - math.pi * (100 - 25) * 4
        self.assertAlmostEqual(reply["volume_mm3"], expected, delta=0.5)

    def test_empty_start(self):
        import math

        sk = _package()[0]
        xy = sk.Sketch(sk.plane_basis((0, 0, 0), (0, 0, 1)))
        xy.add({"kind": "rect", "p1": [0, 0], "p2": [40, 30]})
        hole = sk.Sketch(sk.plane_basis((0, 0, 10), (0, 0, 1)))
        hole.add({"kind": "circle", "c": [20, 15], "r": 5})
        kernel = client.CadKernel(python=_kernel_python())
        try:
            nothing = kernel.build(d.to_dict(d.Design()))           # new designs start empty
            self.assertTrue(nothing.get("empty"))
            self.assertEqual(nothing["volume_mm3"], 0.0)
            self.assertEqual(client.decode_mesh(nothing)[1].shape, (0, 3))
            design = d.Design()
            design.model3d = [sk.extrude_feature(hole, 3, "cut")]
            with self.assertRaisesRegex(client.CadKernelError, "Nothing to cut"):
                kernel.build(d.to_dict(design))
            design.model3d = [sk.extrude_feature(xy, 10, "join"), sk.extrude_feature(hole, 3, "cut")]
            reply = kernel.build(d.to_dict(design))
            self.assertAlmostEqual(reply["volume_mm3"], 40 * 30 * 10 - math.pi * 25 * 3, delta=0.5)
            with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(client.CadKernelError, "empty"):
                kernel.build(d.to_dict(d.Design()), step_path=Path(tmp) / "x.step")
        finally:
            kernel.close()

    def test_closed_spline_extrudes_as_drawn(self):
        """A closed spline's profile is the curve the sketch draws: the
        kernel's volume is its area (sampled finely) x the height."""
        sk = _package()[0]
        s = sk.Sketch(sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add({"kind": "spline", "pts": [[0, 0], [30, -5], [40, 20], [10, 30]], "closed": True})
        loops, holes, _open = s.profiles()
        self.assertEqual((len(loops), [seg[0] for seg in loops[0]], holes), (1, ["B"] * 4, []))
        ring = sk.spline_polyline(s.entities[0], samples=400)
        area = abs(sum(ring[k][0] * ring[k + 1][1] - ring[k + 1][0] * ring[k][1] for k in range(len(ring) - 1))) / 2
        design = d.Design()
        design.model3d = [sk.extrude_feature(s, 10, "join")]
        kernel = client.CadKernel(python=_kernel_python())
        try:
            reply = kernel.build(d.to_dict(design))
        finally:
            kernel.close()
        self.assertAlmostEqual(reply["volume_mm3"], area * 10, delta=area * 10 * 1e-4)

    def test_operations_directions_and_extents(self):
        """New Body, Join, Cut, Intersect; One Side, Two Sides, Symmetric;
        Distance, To Object, All: exact volumes and the bodies' names."""
        sk = _package()[0]
        xy = sk.plane_basis((0, 0, 0), (0, 0, 1))

        def rect(u0, v0, u1, v1, plane=xy):
            s = sk.Sketch(plane)
            s.add({"kind": "rect", "p1": [u0, v0], "p2": [u1, v1]})
            return s

        block = sk.extrude_feature(rect(0, 0, 40, 30), 10, "join", name="Base")
        kernel = client.CadKernel(python=_kernel_python())

        def build(*features):
            design = d.Design()
            design.model3d = list(features)
            return kernel.build(d.to_dict(design))

        try:
            # New Body: apart from the block, named; touching, still its own.
            far = sk.extrude_feature(rect(100, 0, 110, 10), 5, "new", body="Lid")
            reply = build(block, far)
            self.assertEqual([b["name"] for b in reply["bodies"]], ["Body1", "Lid"])
            self.assertAlmostEqual(reply["volume_mm3"], 12000 + 500, delta=0.5)
            # Join touching: one body; join apart: a body of its own.
            on_top = sk.extrude_feature(rect(0, 0, 10, 10, sk.plane_basis((0, 0, 10), (0, 0, 1))), 5, "join")
            self.assertEqual(len(build(block, on_top)["bodies"]), 1)
            self.assertEqual(len(build(block, sk.extrude_feature(rect(100, 0, 110, 10), 5, "join"))["bodies"]), 2)
            # Two Sides from the XY plane: 4 up and 6 down.
            two = sk.extrude_feature(rect(0, 0, 10, 10), 4, "new", direction="two", distance2=6)
            self.assertAlmostEqual(build(two)["volume_mm3"], 100 * 10, delta=0.5)
            # Symmetric: 5 each side of a plane at z = 20.
            sym = sk.extrude_feature(rect(0, 0, 10, 10, sk.plane_basis((0, 0, 20), (0, 0, 1))), 5, "new",
                                     direction="symmetric")
            self.assertAlmostEqual(build(sym)["volume_mm3"], 100 * 10, delta=0.5)
            # Cut through All from the top: a 10 x 10 hole through the block.
            top = sk.plane_basis((0, 0, 10), (0, 0, 1))
            hole = sk.extrude_feature(rect(5, 5, 15, 15, top), 1, "cut", extent="all")
            self.assertAlmostEqual(build(block, hole)["volume_mm3"], 12000 - 1000, delta=0.5)
            # Join All downward from z = 30 reaches the block's bottom (z = 0).
            high = sk.plane_basis((0, 0, 30), (0, 0, 1))
            post = sk.extrude_feature(rect(0, 0, 5, 5, high), 1, "join", extent="all", flip=True)
            self.assertAlmostEqual(build(block, post)["volume_mm3"], 12000 + 25 * 20, delta=1.0)
            # To Object: up from z = 30 to the plane z = 42 (a face picked).
            up_to = sk.extrude_feature(rect(0, 0, 5, 5, high), 1, "new", extent="to",
                                       to={"origin": [0, 0, 42], "normal": [0, 0, 1]})
            self.assertAlmostEqual(build(block, up_to)["volume_mm3"], 12000 + 25 * 12, delta=0.5)
            # Intersect: the block keeps the 20 x 20 corner the profile covers.
            keep = sk.extrude_feature(rect(-10, -10, 20, 20, top), 4, "intersect")
            self.assertAlmostEqual(build(block, keep)["volume_mm3"], 20 * 20 * 4, delta=0.5)
            with self.assertRaisesRegex(client.CadKernelError, "Intersect leaves nothing"):
                build(block, sk.extrude_feature(rect(100, 0, 110, 10, top), 4, "intersect"))
            # A construction plane is checked and changes nothing.
            plane = {"type": "plane", "name": "Plane1", "origin": [0, 0, 30], "normal": [0, 0, 1],
                     "ref": {"label": "XY", "origin": [0, 0, 0], "normal": [0, 0, 1]}, "distance": 30}
            self.assertAlmostEqual(build(block, plane)["volume_mm3"], 12000, delta=0.5)
            with self.assertRaises(client.CadKernelError):
                build(block, dict(plane, normal=[0, 0, 0]))
            # A file from before: join / cut, "through" a cut.
            old = sk.extrude_feature(rect(5, 5, 15, 15, top), 1, "cut", through=True)
            for key in ("direction", "extent", "name"):
                old.pop(key, None)
            self.assertAlmostEqual(build(block, old)["volume_mm3"], 12000 - 1000, delta=0.5)
            # Each face and edge says which body it is on (the Browser hides
            # one body): the block's 6 faces and 12 edges, then the lid's.
            reply = build(block, far)
            _points, triangles, lines = client.decode_mesh(reply)
            _ids, faces = client.decode_faces(reply, len(triangles))
            face_bodies, edge_bodies = client.decode_bodies(reply, faces, len(lines))
            self.assertEqual(list(face_bodies), [0] * 6 + [1] * 6)
            self.assertEqual(list(edge_bodies), [0] * 12 + [1] * 12)
            bad = dict(reply, mesh=dict(reply["mesh"], edge_bodies=[5] * len(lines)))
            with self.assertRaises(client.CadKernelError):
                client.decode_bodies(bad, faces, len(lines))
        finally:
            kernel.close()


@unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
class FilletKernelTest(unittest.TestCase):
    """Fillet and chamfer through the real kernel."""

    @classmethod
    def setUpClass(cls):
        cls.kernel = client.CadKernel(python=_kernel_python())

    @classmethod
    def tearDownClass(cls):
        cls.kernel.close()

    def _build(self, model3d, base3d="design"):
        design = d.Design(base3d=base3d)    # a 200 x 100 x 10 plate
        design.model3d = model3d
        return self.kernel.build(d.to_dict(d.from_dict(d.to_dict(design))))

    def test_volumes_and_edge_mids(self):
        import math

        plain = self._build([])
        lines = client.decode_mesh(plain)[2]
        mids = client.decode_edge_mids(plain, len(lines))
        self.assertEqual(mids.shape, (12, 3))
        front_top = [100.0, 0.0, 10.0]
        self.assertTrue(any(math.dist(m, front_top) < 1e-6 for m in mids))
        r = 3.0
        rounded = self._build([{"type": "fillet", "size": r, "edges": [front_top]}])
        self.assertAlmostEqual(rounded["volume_mm3"], 200000 - 200 * r * r * (1 - math.pi / 4), delta=0.5)
        c = 2.0
        beveled = self._build([{"type": "chamfer", "size": c, "edges": [front_top]}])
        self.assertAlmostEqual(beveled["volume_mm3"], 200000 - 200 * c * c / 2, delta=0.5)

    def test_edge_faces_and_tangent_chains(self):
        plain = self._build([])
        lines = client.decode_mesh(plain)[2]
        faces, chains = client.decode_edge_links(plain, len(lines), len(plain["faces"]))
        # A box: each edge between two faces, each face with four edges,
        # no edge running on smoothly from another.
        self.assertTrue(all(len(f) == 2 for f in faces))
        self.assertEqual(sorted(sum(1 for f in faces if i in f) for i in range(6)), [4] * 6)
        self.assertEqual(len(set(chains)), 12)
        # A rounded edge: the fillet's two seams run on from the sides'
        # edges, so those form chains of three.
        rounded = self._build([{"type": "fillet", "size": 3.0, "edges": [[100.0, 0.0, 10.0]]}])
        lines = client.decode_mesh(rounded)[2]
        _faces, chains = client.decode_edge_links(rounded, len(lines), len(rounded["faces"]))
        sizes = sorted(chains.count(c) for c in set(chains))
        self.assertEqual(sizes[-2:], [3, 3])
        # Broken links are refused.
        for mesh in ({"edge_faces": [[0]], "edge_chains": [0]},
                     {"edge_faces": [[99]] * len(lines), "edge_chains": [0] * len(lines)},
                     {"edge_faces": [[True]] * len(lines), "edge_chains": [0] * len(lines)},
                     {"edge_faces": [[0]] * len(lines), "edge_chains": [-1] * len(lines)}):
            with self.assertRaises(client.CadKernelError):
                client.decode_edge_links({"mesh": mesh}, len(lines), len(rounded["faces"]))
        self.assertEqual(client.decode_edge_links({"mesh": {}}, 3, 1), (None, None))

    def test_refusals_say_why(self):
        with self.assertRaisesRegex(client.CadKernelError, "can't round"):
            self._build([{"type": "fillet", "size": 20, "edges": [[100.0, 0.0, 10.0]]}])
        with self.assertRaisesRegex(client.CadKernelError, "is gone"):
            self._build([{"type": "fillet", "size": 1, "edges": [[100.0, 7.0, 10.0]]}])
        with self.assertRaisesRegex(client.CadKernelError, "no part yet"):
            self._build([{"type": "fillet", "size": 1, "edges": [[0.0, 0.0, 0.0]]}], base3d="empty")


def _modules():
    import importlib as _il

    _package()
    return (_il.import_module("cad_kernel_testpkg.constraints"), _il.import_module("cad_kernel_testpkg.sketch"))


def _line(a, b):
    return {"kind": "line", "p1": list(a), "p2": list(b)}


class GeometricConstraintTest(unittest.TestCase):
    """Geometric constraints (constraints.check_constraint, Sketch.add_constraint,
    sketch.build_constraint): each kind holds, what is tapped first stays,
    bad ones are refused, they survive Edit Sketch and follow deletes."""

    def setUp(self):
        self.cs, self.sk = _modules()
        self.s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        for e in (_line((0, 0), (10, 1)), _line((20, 0), (25, 8)), {"kind": "circle", "c": [50, 5], "r": 4},
                  {"kind": "arc", "c": [0, 30], "r": 5, "a0": 0, "a1": 90}, {"kind": "rect", "p1": [60, 0], "p2": [80, 10]}):
            self.s.add(e)
        self.assertEqual(self.s.cons, [])                       # none of these is level

    def test_spline_points_and_constraints(self):
        """A spline's fit points are points like any other: dragged, held
        coincident, fixed; the curve passes through them; it is mirrored;
        Offset and Dimension refuse it with a reason."""
        sk, cs = self.sk, self.cs
        import importlib as _il

        ops = _il.import_module("cad_kernel_testpkg.sketch_ops")
        s = sk.Sketch(sk.plane_basis((0, 0, 0), (0, 0, 1)))
        line = s.add(_line((0, 0), (10, 0)))
        spline = s.add({"kind": "spline", "pts": [[10.5, 0.2], [20, 10], [30, 0]]})
        self.assertEqual(cs.point_names(s.entities[spline]), ("f0", "f1", "f2"))
        # The curve passes through every fit point.
        drawn = sk.spline_polyline(s.entities[spline])
        for p in s.entities[spline]["pts"]:
            self.assertLess(min(math.dist(p, q) for q in drawn), 1e-9)
        # Its first point put on the line's end.
        s.add_constraint({"kind": "coincident", "a": [line, "p2"], "b": [spline, "f0"]})
        self.assertLess(math.dist(s.entities[spline]["pts"][0], (10, 0)), 1e-6)
        # A middle point dragged; the joined end stays.
        s.move_point([spline, "f1"], (20, 15))
        self.assertLess(math.dist(s.entities[spline]["pts"][1], (20, 15)), 1e-6)
        self.assertLess(math.dist(s.entities[spline]["pts"][0], s.entities[line]["p2"]), 1e-6)
        # Saved and read back.
        again = sk.Sketch(s.plane, s.entities, s.dims, s.cons)
        self.assertEqual(again.entities[spline]["kind"], "spline")
        # Mirrored about the Y axis: the points mirrored, still a spline.
        copy = ops.mirrored(s.entities, [spline], (0, 0), (0, 1))[0]
        self.assertEqual(copy["kind"], "spline")
        self.assertAlmostEqual(copy["pts"][2][0], -30.0)
        with self.assertRaisesRegex(ValueError, "spline"):
            ops.offset(s.entities, [spline], 2)
        with self.assertRaisesRegex(ValueError, "spline"):
            sk.dimension_for(s, spline)
        # Bad ones are refused.
        for bad in ({"kind": "spline", "pts": [[0, 0]]}, {"kind": "spline", "pts": [[0, 0], [0, 0]]},
                    {"kind": "spline", "pts": [[0, 0], [1, 1]], "closed": True},
                    {"kind": "spline", "pts": [[0, 0], [1, 1]], "closed": "yes"}):
            with self.assertRaises(ValueError):
                sk.check_entity(bad)

    def test_coincident_to_the_origin(self):
        """The origin is a point to tap: Coincident puts a point on it (it
        moves there and stays when other values change); on a face the
        origin is the model's, seen in that plane."""
        sk = self.sk
        s = sk.Sketch(sk.plane_basis((0, 0, 0), (0, 0, 1)))     # nothing at the origin yet
        self.assertEqual(s.origin, (0.0, 0.0))
        # A rectangle corner near (not at) the origin, tapped, then the origin.
        s.add({"kind": "rect", "p1": [1.0, 1.5], "p2": [9, 6]})
        index = len(s.entities) - 1
        first = sk.constraint_pick(s, "coincident", (1.0, 1.5), 0.5)
        self.assertEqual(first, ("point", [index, "c0"]))
        origin = sk.constraint_pick(s, "coincident", (0.1, 0.0), 0.5)
        self.assertEqual(origin, ("origin", None))
        con, _hint = sk.build_constraint(s, "coincident", [first, origin])
        self.assertEqual(con, {"kind": "coincident", "a": [index, "c0"], "origin": [0.0, 0.0]})
        s.add_constraint(con)
        self.assertEqual([round(c, 6) for c in s.entities[index]["p1"]], [0.0, 0.0])
        self.assertIn((0.0, 0.0), sk.constraint_points(s, len(s.cons) - 1))
        # The corner stays on the origin when the rectangle's width is set.
        s.add_dimension({"kind": "width", "entity": index, "value": 20.0})
        self.assertEqual([round(c, 6) for c in s.entities[index]["p1"]], [0.0, 0.0])
        # The origin first, then a point; two origins are refused.
        self.assertIsNone(sk.build_constraint(s, "coincident", [origin])[0])
        with self.assertRaises(ValueError):
            sk.build_constraint(s, "coincident", [origin, origin])
        # Saved and read back (check_constraint keeps it).
        again = sk.Sketch(s.plane, s.entities, s.dims, s.cons)
        self.assertEqual(again.cons[-1]["origin"], [0.0, 0.0])
        # On a face 10 mm up, off the origin: the origin seen in the plane.
        face = sk.Sketch(sk.plane_basis((30.0, 20.0, 10.0), (0, 0, 1)))
        self.assertEqual(tuple(round(c, 6) for c in face.origin), (-30.0, -20.0))
        snapped, kind = face.snap((-29.7, -20.1), 1.0, 0.5, extra=[face.origin])
        self.assertEqual((tuple(round(c, 6) for c in snapped), kind), ((-30.0, -20.0), "point"))

    def e(self, i):
        return self.s.entities[i]

    @staticmethod
    def _angle(e):
        return math.atan2(e["p2"][1] - e["p1"][1], e["p2"][0] - e["p1"][0])

    def test_each_kind_holds(self):
        cases = {
            "horizontal": ({"line": [0, "edge"]}, lambda: self.e(0)["p2"][1] - self.e(0)["p1"][1]),
            "vertical": ({"a": [0, "p1"], "b": [1, "p2"]}, lambda: self.e(1)["p2"][0] - self.e(0)["p1"][0]),
            "coincident": ({"a": [0, "p2"], "b": [1, "p1"]}, lambda: math.dist(self.e(0)["p2"], self.e(1)["p1"])),
            "parallel": ({"a": [0, "edge"], "b": [1, "edge"]},
                         lambda: math.sin(self._angle(self.e(0)) - self._angle(self.e(1)))),
            "perpendicular": ({"a": [0, "edge"], "b": [1, "edge"]},
                              lambda: math.cos(self._angle(self.e(0)) - self._angle(self.e(1)))),
            "equal": ({"a": [2, "edge"], "b": [3, "edge"]}, lambda: self.e(2)["r"] - self.e(3)["r"]),
            "tangent": ({"a": [2, "edge"], "b": [3, "edge"]},
                        lambda: math.dist(self.e(2)["c"], self.e(3)["c"]) - self.e(2)["r"] - self.e(3)["r"]),
            "concentric": ({"a": [2, "edge"], "b": [3, "edge"]}, lambda: math.dist(self.e(2)["c"], self.e(3)["c"])),
            "midpoint": ({"a": [3, "c"], "on": [0, "edge"]},
                         lambda: math.dist(self.e(3)["c"], [(a + b) / 2 for a, b in zip(self.e(0)["p1"], self.e(0)["p2"])])),
            "fix": ({"a": [0, "p1"], "at": [0, 0]}, lambda: math.dist(self.e(0)["p1"], (0, 0))),
        }
        for kind, (refs, error) in cases.items():
            with self.subTest(kind=kind):
                self.setUp()
                self.s.add_constraint({"kind": kind, **refs})
                self.assertAlmostEqual(error(), 0.0, places=5)

    def test_point_on_curve_collinear_symmetric_and_a_rectangle_side(self):
        s, cs = self.s, self.cs
        s.add_constraint({"kind": "coincident", "a": [0, "p2"], "on": [2, "edge"]})
        self.assertAlmostEqual(math.dist(self.e(0)["p2"], self.e(2)["c"]), self.e(2)["r"], places=5)
        s.add_constraint({"kind": "collinear", "a": [4, "s0"], "b": [1, "edge"]})   # on the rectangle's bottom
        self.assertAlmostEqual(self.e(1)["p1"][1], 0.0, places=5)
        self.assertAlmostEqual(self.e(1)["p2"][1], 0.0, places=5)
        s.add_constraint({"kind": "symmetric", "a": [2, "c"], "b": [3, "c"], "line": [4, "s1"]})
        mirror_u = self.e(4)["p2"][0]
        self.assertAlmostEqual((self.e(2)["c"][0] + self.e(3)["c"][0]) / 2, mirror_u, places=5)
        self.assertAlmostEqual(self.e(2)["c"][1], self.e(3)["c"][1], places=5)
        self.assertEqual(len(s.cons), 3)
        self.assertIsNotNone(cs)

    def test_first_pick_stays(self):
        before = [list(p) for p in (self.e(0)["p1"], self.e(0)["p2"])]
        self.s.add_constraint({"kind": "parallel", "a": [0, "edge"], "b": [1, "edge"]})
        for p, q in zip(before, (self.e(0)["p1"], self.e(0)["p2"])):
            self.assertAlmostEqual(p[0], q[0], places=3)
            self.assertAlmostEqual(p[1], q[1], places=3)

    def test_tangent_moves_the_circle_rather_than_resizing_it(self):
        self.s.add_constraint({"kind": "tangent", "a": [1, "edge"], "b": [2, "edge"]})
        e = self.e(2)
        self.assertLess(abs(e["r"] - 4.0), 1.0)
        self.assertAlmostEqual(abs(self.cs._side(self.e(1)["p1"], self.e(1)["p2"], e["c"])), e["r"], places=5)

    def test_refused(self):
        s = self.s
        s.add_constraint({"kind": "horizontal", "line": [0, "edge"]})
        with self.assertRaises(ValueError):
            s.add_constraint({"kind": "horizontal", "line": [0, "edge"]})        # already there
        with self.assertRaises(ValueError):
            s.add_constraint({"kind": "vertical", "line": [0, "edge"]})          # squashes the line
        self.assertEqual(len(s.cons), 1)                                         # nothing changed
        for bad in ({"kind": "parallel", "a": [0, "edge"], "b": [2, "edge"]},    # a circle isn't straight
                    {"kind": "concentric", "a": [0, "edge"], "b": [2, "edge"]},
                    {"kind": "tangent", "a": [0, "edge"], "b": [1, "edge"]},
                    {"kind": "equal", "a": [0, "edge"], "b": [2, "edge"]},
                    {"kind": "coincident", "a": [0, "p1"], "on": [0, "edge"]},
                    {"kind": "horizontal", "line": [9, "edge"]},
                    {"kind": "horizontal", "line": [4, "edge"]},                 # a rectangle has sides
                    {"kind": "fix", "a": [0, "p1"], "at": [float("nan"), 0]},
                    {"kind": "fix", "entity": 2, "at": [1, 2]},
                    {"kind": "symmetric", "a": [0, "p1"], "b": [1, "p1"], "line": [0, "edge"]},
                    {"kind": "glue", "a": [0, "p1"]}, "parallel", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.cs.check_constraint(s.entities, bad)

    def test_kept_with_the_feature_and_follows_deletes(self):
        s = self.s
        s.add({"kind": "rect", "p1": [100, 0], "p2": [120, 10]})                 # a closed profile
        s.add_constraint({"kind": "concentric", "a": [2, "edge"], "b": [3, "edge"]})
        feature = self.sk.extrude_feature(s, 5, "join")
        again = self.sk.Sketch(feature["plane"], feature["sketch"], feature["dims"], feature["cons"])
        self.assertEqual(again.cons, s.cons)
        s.remove(0)                                                              # indices shift down
        self.assertEqual(s.cons, [{"kind": "concentric", "a": [1, "edge"], "b": [2, "edge"]}])
        s.remove(1)                                                              # its circle: it goes
        self.assertEqual(s.cons, [])

    def test_level_lines_get_one_and_old_sketches_too(self):
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add(_line((0, 0), (10, 0)))
        s.add(_line((10, 0), (10, 5)))
        self.assertEqual(s.cons, [{"kind": "horizontal", "line": [0, "edge"]}, {"kind": "vertical", "line": [1, "edge"]}])
        old = self.sk.Sketch(s.plane, s.entities, [])                            # saved before constraints
        self.assertEqual(old.cons, s.cons)
        self.assertEqual(self.sk.Sketch(s.plane, s.entities, [], []).cons, [])   # saved with none

    def test_construction_stays_through_a_solve(self):
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add(dict(_line((0, 0), (10, 0)), construction=True))
        s.add_dimension({"kind": "length", "entity": 0, "value": 20})
        self.assertTrue(s.entities[0]["construction"])

    def test_build_from_taps(self):
        sk, s = self.sk, self.s
        con, hint = sk.build_constraint(s, "parallel", [("curve", [0, "edge"])])
        self.assertIsNone(con)
        self.assertIn("second", hint)
        con, _hint = sk.build_constraint(s, "parallel", [("curve", [0, "edge"]), ("curve", [4, "s1"])])
        self.assertEqual(con, {"kind": "parallel", "a": [0, "edge"], "b": [4, "s1"]})
        with self.assertRaises(ValueError):
            sk.build_constraint(s, "parallel", [("curve", [0, "edge"]), ("curve", [2, "edge"])])
        con, _hint = sk.build_constraint(s, "coincident", [("point", [0, "p2"]), ("curve", [2, "edge"])])
        self.assertEqual(con, {"kind": "coincident", "a": [0, "p2"], "on": [2, "edge"]})
        con, _hint = sk.build_constraint(s, "fix", [("curve", [2, "edge"])])
        self.assertEqual(con, {"kind": "fix", "entity": 2, "at": [50.0, 5.0, 4.0]})
        con, _hint = sk.build_constraint(s, "horizontal", [("curve", [0, "edge"])])
        self.assertEqual(con, {"kind": "horizontal", "line": [0, "edge"]})
        # A tap: a point for the kinds that take one, else the shape (a
        # circle's centre picks the circle).
        self.assertEqual(sk.constraint_pick(s, "coincident", (10, 1.1), 0.5), ("point", [0, "p2"]))
        self.assertEqual(sk.constraint_pick(s, "concentric", (50, 5), 0.5), ("curve", [2, "edge"]))
        self.assertEqual(sk.constraint_pick(s, "parallel", (70, 10.1), 0.5), ("curve", [4, "s2"]))

    def test_badges_one_per_shape_apart_and_tappable(self):
        s = self.s
        s.add_constraint({"kind": "parallel", "a": [0, "edge"], "b": [1, "edge"]})
        s.add_constraint({"kind": "equal", "a": [0, "edge"], "b": [1, "edge"]})
        marks = self.sk.constraint_marks(s, 0.5)
        self.assertEqual([(i, k) for i, k, _c in marks],
                         [(0, "parallel"), (0, "parallel"), (1, "equal"), (1, "equal")])
        centres = [c for _i, _k, c in marks]
        for n, a in enumerate(centres):
            for b in centres[n + 1:]:
                self.assertGreaterEqual(math.dist(a, b), 2.2 * 0.5 - 1e-9)
        self.assertEqual(self.sk.constraint_at(s, centres[2], 0.5), 1)
        self.assertIsNone(self.sk.constraint_at(s, (500, 500), 0.5))
        for kind in self.sk.CONSTRAINT_NAMES:
            self.assertTrue(self.sk.constraint_glyph(kind, (0, 0), 1.0))


class SketchTrimTest(unittest.TestCase):
    """Trim: the piece between the crossings either side of the tap goes."""

    def setUp(self):
        self.cs, self.sk = _modules()
        self.plane = {"origin": [0, 0, 0], "normal": [0, 0, 1], "xdir": [1, 0, 0]}

    def _two_rects(self):
        s = self.sk.Sketch(self.plane)
        s.add({"kind": "rect", "p1": [0, 0], "p2": [30, 30]})
        s.add({"kind": "rect", "p1": [20, 20], "p2": [50, 40]})
        return s

    def test_rectangle_side_inside_the_other_goes(self):
        s = self._two_rects()
        target = self.sk.trim_target(s, (30, 25), 1.0)
        self.assertEqual((target["index"], target["part"]), (0, "s1"))
        self.assertEqual(self.sk.trim_polyline(target), [(30.0, 20.0), (30.0, 30.0)])
        self.sk.trim(s, target)
        kinds = [e["kind"] for e in s.entities]
        self.assertEqual(kinds, ["rect", "line", "line", "line", "line"])   # four sides, one shorter
        lines = [(tuple(e["p1"]), tuple(e["p2"])) for e in s.entities[1:]]
        self.assertIn(((30.0, 0.0), (30.0, 20.0)), lines)
        self.assertNotIn(((30.0, 0.0), (30.0, 30.0)), lines)
        # The cut end sits on the other rectangle's bottom side; corners joined.
        cons = s.cons
        self.assertTrue(any(c["kind"] == "coincident" and c.get("on") == [0, "s0"] for c in cons))
        joins = [c for c in cons if c["kind"] == "coincident" and "b" in c]
        self.assertEqual(len(joins), 3)            # the corners that still meet
        # Nothing moved: a solve leaves the shapes as they are.
        solved = self.cs.solve(s.entities, s.dims, (), s.cons)
        for a, b in zip(solved, s.entities):
            for key in ("p1", "p2"):
                self.assertAlmostEqual(math.dist(a[key], b[key]), 0.0, places=6)

    def test_line_without_crossings_goes_whole_and_middle_piece(self):
        s = self.sk.Sketch(self.plane)
        s.add({"kind": "line", "p1": [0, 0], "p2": [40, 0]})
        s.add({"kind": "line", "p1": [10, -5], "p2": [10, 5]})
        s.add({"kind": "line", "p1": [30, -5], "p2": [30, 5]})
        target = self.sk.trim_target(s, (20, 0.2), 1.0)
        self.sk.trim(s, target)                    # the middle between the two crossings
        spans = sorted(tuple(e["p1"]) + tuple(e["p2"]) for e in s.entities if e["p1"][1] == e["p2"][1])
        self.assertEqual(spans, [(0.0, 0.0, 10.0, 0.0), (30.0, 0.0, 40.0, 0.0)])
        lone = self.sk.Sketch(self.plane)
        lone.add({"kind": "line", "p1": [0, 0], "p2": [40, 0]})
        self.sk.trim(lone, self.sk.trim_target(lone, (5, 0), 1.0))
        self.assertEqual(lone.entities, [])

    def test_circle_becomes_an_arc(self):
        s = self.sk.Sketch(self.plane)
        s.add({"kind": "circle", "c": [0, 0], "r": 10})
        s.add({"kind": "line", "p1": [-20, 0], "p2": [20, 0]})
        target = self.sk.trim_target(s, (0, 10), 1.0)       # the top half
        self.sk.trim(s, target)
        arc = [e for e in s.entities if e["kind"] == "arc"][0]
        a, b = self.sk.arc_ends(arc)
        self.assertAlmostEqual(a[0], -10.0)            # from the left, under, to the right
        self.assertAlmostEqual(b[0], 10.0)
        self.assertAlmostEqual(self.sk._sweep(arc), 180.0)
        self.assertLess(self.sk._polar(arc["c"], arc["r"], arc["a0"] + 90.0)[1], 0.0)

    def test_drag_crosses_several_and_open_ends(self):
        s = self._two_rects()
        self.assertEqual(self.sk.open_ends(s), [])
        hits = self.sk.stroke_targets(s, [(15, 35), (60, 34)])
        # It crosses the second rectangle's two upright sides (x 20 and 50).
        self.assertEqual(sorted((t["index"], t["part"]) for _p, t in hits), [(1, "s1"), (1, "s3")])
        for p, _t in hits:
            target = self.sk.trim_target(s, p, self.sk._JOIN)
            if target is not None:
                self.sk.trim(s, target)
        ends = self.sk.open_ends(s)
        # The top line hangs free (both ends), and the bottom line's right
        # end lost the side it met.
        self.assertEqual(sorted((round(p[0], 6), round(p[1], 6)) for p in ends),
                         [(20.0, 40.0), (50.0, 20.0), (50.0, 40.0)])


class SketchOpsTest(unittest.TestCase):
    """Mirror, patterns, offset and fillet (sketch_ops.py)."""

    def setUp(self):
        import importlib as _il
        self.cs, self.sk = _modules()
        self.ops = _il.import_module("cad_kernel_testpkg.sketch_ops")

    def test_mirror_and_patterns(self):
        ents = [{"kind": "rect", "p1": [10, 0], "p2": [20, 5]}, {"kind": "arc", "c": [0, 0], "r": 5, "a0": 0, "a1": 90}]
        out = self.ops.mirrored(ents, [0, 1], (0, -1), (0, 1))
        self.assertEqual(out[0], {"kind": "rect", "p1": [-20.0, 0.0], "p2": [-10.0, 5.0]})
        self.assertAlmostEqual(out[1]["a0"], 90.0)              # the arc runs the other way
        self.assertAlmostEqual(out[1]["a1"], 180.0)
        self.assertEqual(len(self.ops.mirrored(ents, [0], (0, 0), (1, 1))), 1)   # 45 degrees: still a rect
        self.assertEqual([e["kind"] for e in self.ops.mirrored(ents, [0], (0, 0), (2, 1))], ["line"] * 4)
        circle = [{"kind": "circle", "c": [10, 0], "r": 1}]
        centres = [tuple(round(c, 6) for c in e["c"]) for e in self.ops.circular(circle, [0], (0, 0), 4)]
        self.assertEqual(centres, [(0.0, 10.0), (-10.0, 0.0), (0.0, -10.0)])
        centres = [tuple(round(c, 3) for c in e["c"]) for e in self.ops.circular(circle, [0], (0, 0), 3, 90)]
        self.assertEqual(centres, [(7.071, 7.071), (0.0, 10.0)])
        grid = self.ops.rectangular([{"kind": "circle", "c": [0, 0], "r": 1}], [0], 3, 10, 2, 5)
        self.assertEqual([e["c"] for e in grid], [[10, 0], [20, 0], [0, 5], [10, 5], [20, 5]])
        with self.assertRaises(ValueError):
            self.ops.circular(circle, [0], (0, 0), 1)
        with self.assertRaises(ValueError):
            self.ops.rectangular(circle, [], 3, 10)

    def test_offset(self):
        square = [{"kind": "line", "p1": [0, 0], "p2": [10, 0]}, {"kind": "line", "p1": [10, 0], "p2": [10, 10]},
                  {"kind": "line", "p1": [10, 10], "p2": [0, 10]}, {"kind": "line", "p1": [0, 10], "p2": [0, 0]}]
        out = self.ops.offset(square, range(4), 1)                # outward, corners re-met
        self.assertEqual(out[0], {"kind": "line", "p1": [-1.0, -1.0], "p2": [11.0, -1.0]})
        self.assertEqual(self.ops.offset(square, range(4), -1)[0]["p1"], [1.0, 1.0])
        self.assertEqual(self.ops.offset(square, [0, 1], 1)[1], {"kind": "line", "p1": [9.0, 1.0], "p2": [9.0, 10.0]})
        slot = [{"kind": "line", "p1": [0, 0], "p2": [10, 0]}, {"kind": "arc", "c": [10, 5], "r": 5, "a0": -90, "a1": 90},
                {"kind": "line", "p1": [10, 10], "p2": [0, 10]}, {"kind": "arc", "c": [0, 5], "r": 5, "a0": 90, "a1": 270}]
        out = self.ops.offset(slot, range(4), 1)
        self.assertEqual([e.get("r") for e in out], [None, 6.0, None, 6.0])
        self.assertEqual(out[0]["p1"], [0.0, -1.0])
        shapes = [{"kind": "circle", "c": [0, 0], "r": 3}, {"kind": "rect", "p1": [0, 0], "p2": [4, 4]}]
        out = self.ops.offset(shapes, [0, 1], 1)
        self.assertEqual((out[0]["r"], out[1]["p1"], out[1]["p2"]), (4.0, [-1.0, -1.0], [5.0, 5.0]))
        with self.assertRaises(ValueError):
            self.ops.offset(shapes, [0], -5)                     # bigger than the radius

    def test_badges_hide_when_their_shapes_are_small_on_screen(self):
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add({"kind": "line", "p1": [0, 0], "p2": [10, 0]})          # a horizontal constraint
        s.add({"kind": "line", "p1": [0, 5], "p2": [100, 5]})
        self.assertEqual(len(self.sk.constraint_marks(s, 0.35)), 2)  # close up: both
        # Zoomed out (a badge 5 mm wide): the 10 mm line's badge goes (it
        # can't be tapped either), the 100 mm line's stays.
        self.assertEqual([m[0] for m in self.sk.constraint_marks(s, 2.5)], [1])
        self.assertIsNone(self.sk.constraint_at(s, (5, 0), 2.5))
        self.assertEqual(self.sk.constraint_marks(s, 20.0), [])       # further out: none

    def test_fillet_a_rectangle_corner(self):
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add({"kind": "rect", "p1": [0, 0], "p2": [20, 10]})
        index = self.ops.fillet(s, (20.1, 10.1), 2, 1.0)
        arc = s.entities[index]
        self.assertEqual((arc["c"], arc["r"], arc["a0"], arc["a1"]), ([18.0, 8.0], 2.0, 0.0, 90.0))
        self.assertEqual([e["kind"] for e in s.entities], ["line", "line", "line", "line", "arc"])
        kinds = sorted(c["kind"] for c in s.cons if index in self.cs.constraint_entities(c))
        self.assertEqual(kinds, ["coincident", "coincident", "tangent", "tangent"])
        solved = self.cs.solve(s.entities, s.dims, (), s.cons)   # all already met
        for a, b in zip(solved, s.entities):
            for key in ("p1", "p2", "c"):
                if key in a:
                    self.assertAlmostEqual(math.dist(a[key], b[key]), 0.0, places=6)
        with self.assertRaises(ValueError):
            self.ops.fillet(s, (0, 0), 50, 1.0)                  # too big for the lines
        with self.assertRaises(ValueError):
            self.ops.fillet(s, (50, 50), 2, 1.0)                 # no corner there

    def test_corners_and_round_corners(self):
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add({"kind": "rect", "p1": [0, 0], "p2": [20, 10]})
        s.add({"kind": "line", "p1": [50, 0], "p2": [60, 0]})
        s.add({"kind": "line", "p1": [60, 0], "p2": [70, 0]})     # in line: no corner
        s.add({"kind": "line", "p1": [70, 0], "p2": [70, 9]})
        found = self.ops.corners(s)
        self.assertEqual(len(found), 5)
        self.assertEqual(len({shape for _p, shape in found}), 2)
        self.assertEqual(len(self.ops.corner_group(s, (65, 0.1), 1.0, "shape")), 1)
        self.assertEqual(self.ops.corner_group(s, (65, 5), 1.0, "corner"), [])
        out = self.ops.round_corners(s, [p for p, _sh in found], 1.0, "fillet")
        self.assertEqual(sum(1 for e in out.entities if e["kind"] == "arc"), 5)
        self.assertEqual(s.entities[0]["kind"], "rect")             # the original untouched
        with self.assertRaisesRegex(ValueError, "Corner 1"):
            self.ops.round_corners(s, [(5, 5)], 1.0, "fillet")
        with self.assertRaises(ValueError):
            self.ops.round_corners(s, [], 1.0, "chamfer")

    def test_chamfer_a_corner(self):
        """Chamfer: the corner cut by a line 3 mm along each side, ends
        held on it, the profile still closed (one loop, 5 sides)."""
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add({"kind": "rect", "p1": [0, 0], "p2": [20, 10]})
        index = self.ops.chamfer(s, (20.1, 10.1), 3, 1.0)
        cut = s.entities[index]
        self.assertEqual(sorted([tuple(cut["p1"]), tuple(cut["p2"])]), [(17.0, 10.0), (20.0, 7.0)])
        kinds = sorted(c["kind"] for c in s.cons if index in self.cs.constraint_entities(c))
        self.assertEqual(kinds, ["coincident", "coincident"])
        loops, holes, open_count = s.profiles()
        self.assertEqual((len(loops), len(loops[0]), holes, open_count), (1, 5, [], 0))
        solved = self.cs.solve(s.entities, s.dims, (), s.cons)   # all already met
        for a, b in zip(solved, s.entities):
            for key in ("p1", "p2"):
                self.assertAlmostEqual(math.dist(a[key], b[key]), 0.0, places=6)
        with self.assertRaises(ValueError):
            self.ops.chamfer(s, (0, 0), 50, 1.0)                 # too big for the lines
        with self.assertRaises(ValueError):
            self.ops.chamfer(s, (50, 50), 2, 1.0)                # no corner there


class ConstraintSolverTest(unittest.TestCase):
    """constraints.solve: dimensions hold, joined ends stay joined,
    horizontal / vertical lines stay so, anchors stay put."""

    def setUp(self):
        self.cs, self.sk = _modules()

    def _box(self):
        return [_line((0, 0), (40, 0)), _line((40, 0), (40, 20)), _line((40, 20), (0, 20)), _line((0, 20), (0, 0))]

    # Level and plumb are constraints of their own (Sketch.add gives a
    # drawn box these).
    _LEVEL = [{"kind": "horizontal", "line": [0, "edge"]}, {"kind": "vertical", "line": [1, "edge"]},
              {"kind": "horizontal", "line": [2, "edge"]}, {"kind": "vertical", "line": [3, "edge"]}]

    def test_freedom_counts_what_is_left_to_fix(self):
        """constraints.freedom: (free, total); each dimension or constraint
        takes what it really removes (a repeated one counts once), joined
        ends take 2, and the origin pins the sketch in place."""
        cs = self.cs
        box = self._box()
        self.assertEqual(cs.freedom([]), (0, 0))
        self.assertEqual(cs.freedom(box), (8, 16))           # 4 joined corners: 8 left
        self.assertEqual(cs.freedom(box, (), self._LEVEL), (4, 16))   # left: where it is, its size
        dims = [{"kind": "length", "entity": 0, "value": 40.0}, {"kind": "length", "entity": 1, "value": 20.0}]
        origin = [{"kind": "coincident", "a": [0, "p1"], "origin": [0.0, 0.0]}]
        self.assertEqual(cs.freedom(box, dims, self._LEVEL), (2, 16))
        self.assertEqual(cs.freedom(box, dims, self._LEVEL + origin), (0, 16))           # fully defined
        self.assertEqual(cs.freedom(box, dims, self._LEVEL + self._LEVEL + origin), (0, 16))

    def assertPoint(self, p, q):
        self.assertAlmostEqual(p[0], q[0], places=5)
        self.assertAlmostEqual(p[1], q[1], places=5)

    def test_closed_shape_stays_closed(self):
        dim = {"kind": "length", "entity": 0, "value": 50.0}
        out = self.cs.solve(self._box(), [dim], self.cs.anchors(dim), self._LEVEL)
        self.assertPoint(out[0]["p1"], (0, 0))                   # the anchor
        self.assertPoint(out[0]["p2"], (50, 0))
        self.assertPoint(out[1]["p1"], (50, 0))                  # joined, still vertical
        self.assertPoint(out[1]["p2"], (50, 20))
        self.assertPoint(out[2]["p1"], (50, 20))

    def test_rect_circle_arc_and_distances(self):
        cs = self.cs
        rect = cs.solve([{"kind": "rect", "p1": [0, 0], "p2": [-40, 20]}],
                        [{"kind": "width", "entity": 0, "value": 25.0}], [[0, "c0"]])
        self.assertPoint(rect[0]["p2"], (-25, 20))                # drawn leftwards: stays leftwards
        circle = cs.solve([{"kind": "circle", "c": [5, 5], "r": 3}],
                          [{"kind": "diameter", "entity": 0, "value": 10}], [[0, "c"]])
        self.assertAlmostEqual(circle[0]["r"], 5.0, places=6)
        two = [{"kind": "circle", "c": [0, 0], "r": 3}, {"kind": "circle", "c": [20, 7], "r": 3}]
        d = {"kind": "distance", "a": [0, "c"], "b": [1, "c"], "axis": "horizontal", "value": 30}
        moved = cs.solve(two, [d], cs.anchors(d))
        self.assertPoint(moved[0]["c"], (0, 0))
        self.assertPoint(moved[1]["c"], (30, 7))
        arc = {"kind": "arc", "c": [0, 0], "r": 10, "a0": 0, "a1": 90}
        shape = [_line((-20, 0), (10, 0)), arc, _line((0, 10), (-20, 10)), _line((-20, 10), (-20, 0))]
        out = cs.solve(shape, [{"kind": "radius", "entity": 1, "value": 15}], [[1, "c"]])
        self.assertAlmostEqual(out[1]["r"], 15.0, places=5)
        self.assertPoint(out[0]["p2"], cs.point(out, [1, "p1"]))  # the arc's ends stay on the lines
        self.assertPoint(out[2]["p1"], cs.point(out, [1, "p2"]))

    def test_conflict_is_refused(self):
        dims = [{"kind": "length", "entity": 0, "value": 50.0}, {"kind": "length", "entity": 2, "value": 10.0}]
        with self.assertRaises(self.cs.ConstraintError):
            self.cs.solve(self._box(), dims, cons=self._LEVEL)

    def test_bad_dimensions_are_refused(self):
        box = self._box()
        for bad in ({"kind": "length", "entity": 9, "value": 5}, {"kind": "diameter", "entity": 0, "value": 5},
                    {"kind": "length", "entity": 0, "value": float("nan")},
                    {"kind": "distance", "a": [0, "p1"], "b": [0, "p1"], "value": 5},
                    {"kind": "distance", "a": [0, "zz"], "b": [1, "p2"], "value": 5},
                    {"kind": "weird", "value": 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.cs.check_dimension(box, bad)


class SketchDimensionTest(unittest.TestCase):
    def setUp(self):
        self.cs, self.sk = _modules()
        self.sketch = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        for a, b in (((0, 0), (40, 0)), ((40, 0), (40, 20)), ((40, 20), (0, 20)), ((0, 20), (0, 0))):
            self.sketch.add(_line(a, b))

    def test_dimensions_drive_and_hold(self):
        s = self.sketch
        s.add_dimension({"kind": "length", "entity": 0, "value": 50.0})
        s.add_dimension({"kind": "length", "entity": 1, "value": 30.0})
        self.assertAlmostEqual(math.dist(s.entities[0]["p1"], s.entities[0]["p2"]), 50.0, places=5)
        with self.assertRaisesRegex(ValueError, "already"):
            s.add_dimension({"kind": "length", "entity": 0, "value": 60.0})
        s.set_dimension(0, 70.0)
        self.assertAlmostEqual(math.dist(s.entities[0]["p1"], s.entities[0]["p2"]), 70.0, places=5)
        self.assertAlmostEqual(math.dist(s.entities[1]["p1"], s.entities[1]["p2"]), 30.0, places=5)
        before = [dict(e) for e in s.entities]
        with self.assertRaises(ValueError):                       # can't hold: nothing changes
            s.add_dimension({"kind": "length", "entity": 2, "value": 5.0})
        self.assertEqual(s.entities, before)
        self.assertEqual(len(s.dims), 2)
        feature = self.sk.extrude_feature(s, 5.0, "join")
        self.assertEqual(len(feature["dims"]), 2)                 # kept for Edit Sketch
        again = self.sk.Sketch(feature["plane"], feature["sketch"], feature["dims"])
        self.assertEqual(again.dims, s.dims)
        s.remove_last()                                          # the left line: its dims would go too
        self.assertEqual(len(s.dims), 2)
        s.remove_dimension(0)
        self.assertEqual(len(s.dims), 1)

    def test_taps_find_points_and_shapes(self):
        s = self.sketch
        self.assertEqual(s.nearest_point((40.2, 0.1), 1.0), [0, "p2"])
        self.assertEqual(s.nearest_entity((20, 0.3), 1.0), (0, None))
        dim = self.sk.dimension_for(s, 0)
        self.assertEqual((dim["kind"], dim["value"]), ("length", 40.0))
        d = self.sk.distance_between(s, [0, "p1"], [1, "p2"])
        self.assertEqual(d["axis"], "aligned")
        self.assertAlmostEqual(d["value"], math.hypot(40, 20))
        self.assertEqual(self.sk.distance_between(s, [0, "p1"], [0, "p2"])["axis"], "horizontal")
        lines, text = self.sk.dimension_graphics(s, dim, 1.0)
        self.assertEqual(len(lines), 4)                          # 2 extension lines, the line broken round its value
        self.assertLess(text[1], 0)                              # under the bottom line
        # Extension lines: off the shape by half a gap, half a gap past the line.
        self.assertEqual([round(v, 6) for v in lines[0][0]], [0.0, -0.5])
        self.assertAlmostEqual(lines[0][1][1], self.sk.dimension_line(s, dim, 1.0)[0][1] - 0.5)
        self.assertEqual(self.sk.dimension_text({"kind": "diameter", "value": 12.5}), "Ø12.5")

    def test_dimension_arrows_and_placement(self):
        s = self.sketch
        dim = self.sk.dimension_for(s, 0)                        # 40 mm, long enough: arrows inside
        arrows = self.sk.dimension_arrows(s, dim, 1.0)
        self.assertEqual(len(arrows), 2)
        p, q = self.sk.dimension_line(s, dim, 1.0)
        tips = sorted(a[0] for a in arrows)
        self.assertEqual(tips, sorted([tuple(p), tuple(q)]))     # tips on the extension lines
        for tip, b1, b2 in arrows:
            base = ((b1[0] + b2[0]) / 2, (b1[1] + b2[1]) / 2)
            self.assertAlmostEqual(math.dist(tip, base), 2.0)
            self.assertGreater(abs(base[0] - 20.0), 0)           # pointing out, from the middle
            self.assertLess(abs(base[0] - 20.0), abs(tip[0] - 20.0))
        short = {"kind": "distance", "a": [0, "p1"], "b": [0, "p2"], "axis": "horizontal", "value": 40.0}
        tiny = self.sk.dimension_arrows(s, short, 10.0)          # 40 mm, 20 mm arrows: outside
        lines, _text = self.sk.dimension_graphics(s, short, 10.0)
        self.assertEqual(len(lines), 5)                          # the line carried past them
        for tip, b1, _b2 in tiny:
            self.assertGreater(abs(b1[0] - 20.0), abs(tip[0] - 20.0))
        # Placed: the dimension line through the dragged point, kept as "offset".
        placed = self.sk.placed_dimension(s, dim, (10.0, -7.0), 1.0)
        self.assertAlmostEqual(placed["offset"], -7.0)            # along the line's left normal (+v)
        lines, text = self.sk.dimension_graphics(s, placed, 1.0)
        self.assertAlmostEqual(lines[2][0][1], -7.0)
        self.assertEqual([round(v, 6) for v in text], [20.0, -7.0])   # its value in the line's break
        circle = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        circle.add({"kind": "circle", "c": [0, 0], "r": 5})
        diameter = {"kind": "diameter", "entity": 0, "value": 10.0}
        self.assertEqual(len(self.sk.dimension_arrows(circle, diameter, 1.0)), 2)
        up = self.sk.placed_dimension(circle, diameter, (0.0, 20.0), 1.0)
        self.assertAlmostEqual(up["angle"], 90.0)
        circle.add_dimension(up)
        self.assertEqual(self.sk.dimension_at(circle, (0.0, 9.0), 1.0, 1.0), 0)  # on its leader
        self.assertIsNone(self.sk.dimension_at(circle, (9.0, 0.0), 1.0, 1.0))
        with self.assertRaises(ValueError):                      # only the placement may change there
            circle.place_dimension(0, dict(up, value=12.0))
        for bad in ({"offset": "far"}, {"offset": float("inf")}, {"angle": 1e9}):
            with self.assertRaises(ValueError):
                self.cs.check_dimension(s.entities, dict(dim, **bad))

    def test_fill_rings_leave_holes(self):
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add({"kind": "rect", "p1": [0, 0], "p2": [40, 30]})
        s.add({"kind": "circle", "c": [20, 15], "r": 5})
        rings = self.sk.fill_rings(s)
        self.assertEqual(sorted(h for _r, h in rings), [False, True])
        for ring, hole in rings:
            area = 0.5 * sum(ring[k][0] * ring[(k + 1) % len(ring)][1] - ring[(k + 1) % len(ring)][0] * ring[k][1]
                             for k in range(len(ring)))
            self.assertEqual(area < 0, hole)                    # holes clockwise

    def test_overlapping_shapes_fill_as_one(self):
        """Two rectangles that overlap: one outline, their union (crossing
        rings made the triangulator fill wrong triangles)."""
        def filled(*entities):
            s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
            for e in entities:
                s.add(e)
            rings = self.sk.fill_rings(s)
            return rings, sum(self.sk._signed_area(r) for r, _h in rings)

        def rect(a, b, c, d):
            return {"kind": "rect", "p1": [a, b], "p2": [c, d]}

        rings, area = filled(rect(0, 0, 20, 20), rect(10, 10, 31, 31))
        self.assertEqual(len(rings), 1)
        self.assertAlmostEqual(area, 400 + 441 - 100)
        rings, area = filled(rect(0, 0, 10, 10), rect(10, 0, 20, 10))       # a shared side
        self.assertEqual(len(rings), 1)
        self.assertAlmostEqual(area, 200)
        rings, area = filled(rect(0, 8, 30, 12), rect(13, 0, 17, 30))       # a plus
        self.assertAlmostEqual(area, 224)
        # An overlapping pair inside a bigger rectangle is a hole in it.
        rings, area = filled(rect(-10, -10, 50, 50), rect(0, 0, 20, 20), rect(10, 10, 31, 31))
        self.assertEqual(sorted(h for _r, h in rings), [False, True])
        self.assertAlmostEqual(area, 3600 - 741)
        # Extrude: a smaller rectangle over a bigger one's corner is joined,
        # not a hole (only its first corner was inside).
        s = self.sk.Sketch(self.sk.plane_basis((0, 0, 0), (0, 0, 1)))
        s.add(rect(0, 0, 30, 30))
        s.add(rect(20, 20, 40, 40))
        self.assertEqual(s.profiles()[1], [])


class PluginsPageShutdownTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_page_shutdown_is_called(self):
        from cnc_ui.widgets.plugins_page import PluginsPage

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "with_page"
            folder.mkdir()
            (folder / "plugin.json").write_text(json.dumps({
                "id": "with_page", "name": "With Page", "version": "1.0.0", "api_version": 1}),
                encoding="utf-8")
            (folder / "plugin.py").write_text(textwrap.dedent("""
                from PySide6.QtWidgets import QWidget
                from cnc_ui.plugins import Plugin
                STOPPED = []
                class Page(QWidget):
                    def shutdown(self):
                        STOPPED.append(1)
                class P(Plugin):
                    def create_page(self, parent):
                        return Page(parent)
                def create_plugin(context):
                    return P(context)
            """), encoding="utf-8")
            state = _State()
            state.ids = {"with_page"}
            manager = PluginManager(plugins_dir=tmp, state=state)
            manager.start()
            module = manager._running["with_page"].module
            page = PluginsPage()
            page.bind(manager)
            page.shutdown()
            self.assertEqual(module.STOPPED, [1])
            manager.set_enabled("with_page", False)
            self.assertEqual(module.STOPPED, [1, 1])


_FAKE_WORKER = textwrap.dedent("""
    import json, sys, time
    print(json.dumps({"ready": True, "version": "fake", "load_s": 0.0}), flush=True)
    for line in sys.stdin:
        r = json.loads(line)
        if r["op"] == "crash":
            sys.exit(3)
        if r["op"] == "memory":
            sys.exit(86)
        if r["op"] == "refuse":
            print(json.dumps({"id": r["id"], "ok": False, "error": "bad design"}), flush=True)
            continue
        if r["op"] == "stall":
            time.sleep(30)
        print(json.dumps({"id": r["id"], "ok": True, "echo": r.get("value")}), flush=True)
""")


class PluginClientTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        fake = Path(self.tmp.name) / "fake_worker.py"
        fake.write_text(_FAKE_WORKER, encoding="utf-8")
        self.kernel = client.CadKernel(python=sys.executable, worker=fake, request_timeout=3)

    def tearDown(self):
        self.kernel.close()
        self.tmp.cleanup()

    def test_protocol(self):
        self.assertEqual(self.kernel.request("echo", value=4)["echo"], 4)
        with self.assertRaisesRegex(client.CadKernelError, "stopped"):
            self.kernel.request("crash")
        self.assertEqual(self.kernel.request("echo", value=5)["echo"], 5)
        with self.assertRaisesRegex(client.CadKernelError, "didn't answer"):
            self.kernel.request("stall")

    def test_serious_failures_are_marked(self):
        # A refused design is the operator's to fix; a stopped or hung
        # worker is a fault for the Problems tab and the log.
        with self.assertRaises(client.CadKernelError) as refused:
            self.kernel.request("refuse")
        self.assertFalse(refused.exception.serious)
        with self.assertRaises(client.CadKernelError) as crashed:
            self.kernel.request("crash")
        self.assertTrue(crashed.exception.serious)
        with self.assertRaisesRegex(client.CadKernelError, "more memory") as memory:
            self.kernel.request("memory")
        self.assertTrue(memory.exception.serious)
        with self.assertRaises(client.CadKernelError) as hung:
            self.kernel.request("stall")
        self.assertTrue(hung.exception.serious)

    def test_refuses_to_start_when_memory_is_short(self):
        with mock.patch.object(client, "available_memory_mb", return_value=client.MIN_FREE_MB - 1):
            with self.assertRaisesRegex(client.CadKernelError, "Not enough free memory") as ctx:
                self.kernel.request("echo", value=1)
        self.assertTrue(ctx.exception.serious)
        self.assertFalse(self.kernel.running())
        self.assertEqual(self.kernel.request("echo", value=2)["echo"], 2)

    def test_stop_reasons(self):
        self.assertIn("more memory", client.stop_reason(client.EXIT_MEMORY, ""))
        self.assertIn("by the system", client.stop_reason(-9, ""))
        self.assertIn("(boom)", client.stop_reason(1, "boom"))
        self.assertEqual(client.EXIT_MEMORY, worker.EXIT_MEMORY)

    def test_venv_is_in_the_plugins_data_folder(self):
        # plugins/<id>/ -> plugins/.<id>.data/venv: kept across updates.
        self.assertEqual(client.VENV, ROOT / "plugins" / ".cad_kernel.data" / "venv")

    def test_worker_checks_fillet_and_chamfer(self):
        def ops(feature):
            return worker.check_model3d([feature])

        good = ops({"type": "fillet", "size": 2, "edges": [[1, 2, 3]]})
        self.assertEqual(good[0]["edges"], [[1.0, 2.0, 3.0]])
        self.assertEqual(ops({"type": "chamfer", "size": 1, "edges": [[0, 0, 0]]})[0]["type"], "chamfer")
        for bad in ({"type": "fillet", "size": 2, "edges": []},
                    {"type": "fillet", "size": 0, "edges": [[0, 0, 0]]},
                    {"type": "fillet", "size": 2, "edges": [[0, 0]]},
                    {"type": "fillet", "size": 2, "edges": [[0, 0, float("nan")]]},
                    {"type": "chamfer", "size": 2, "edges": [[0, 0, 0]] * (worker.MAX_EDGE_REFS + 1)}):
            with self.subTest(bad=bad), self.assertRaises(worker.InputError):
                ops(bad)

    def test_worker_checks(self):
        plate, features = worker.check_design(_design())
        self.assertEqual(len(features), 2)
        bad = _design()
        bad["features"][0]["depth"] = float("inf")
        with self.assertRaises(worker.InputError):
            worker.check_design(bad)


class WorkerGuardTest(unittest.TestCase):
    """The worker's own limits, run in a child Python so the test process
    keeps its priority."""

    def _child(self, code):
        import subprocess

        return subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(PLUGIN)!r})\n"
                               "import worker\n" + textwrap.dedent(code)],
                              capture_output=True, text=True, timeout=30)

    def test_memory_limit_range(self):
        self.assertTrue(800 <= worker.memory_limit_mb() <= 2000)

    @unittest.skipUnless(sys.platform.startswith("linux"), "nice and oom_score_adj are Linux")
    def test_be_gentle(self):
        done = self._child("""
            import os
            worker.be_gentle()
            print(os.nice(0), open("/proc/self/oom_score_adj").read().strip())
        """)
        self.assertEqual(done.stdout.split(), [str(os.nice(0) + worker.NICE), "1000"], done.stderr)

    @unittest.skipUnless(os.path.exists("/proc/self/statm"), "the memory guard reads /proc")
    def test_memory_guard_ends_the_worker(self):
        done = self._child("""
            import time
            worker._watch_memory(1.0)   # 1 MB: any Python is over it
            time.sleep(5)
        """)
        self.assertEqual(done.returncode, worker.EXIT_MEMORY)
        self.assertIn("memory limit", done.stderr)


class KernelSetupTest(unittest.TestCase):
    def test_refuses_without_disk_space(self):
        setup = _load_in_package("kernel_setup")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(setup, "free_mb", return_value=setup.REQUIRED_FREE_MB - 1), \
                mock.patch.object(setup, "DATA", Path(tmp) / ".cad_kernel.data"), \
                mock.patch.object(setup, "_run") as run:
            with self.assertRaisesRegex(RuntimeError, "Not enough free disk space"):
                setup.install(lambda _line: None, venv=Path(tmp) / ".cad_kernel.data" / "venv")
            run.assert_not_called()
            self.assertFalse((Path(tmp) / ".cad_kernel.data").exists())

    @unittest.skipIf(sys.platform == "win32", "nice / ionice are Unix")
    def test_pip_runs_at_low_priority(self):
        setup = _load_in_package("kernel_setup")
        command = setup._gentle(["python", "-m", "pip"])
        self.assertEqual(command[-3:], ["python", "-m", "pip"])
        if shutil.which("nice"):
            self.assertIn("nice", command)


class SessionStoppedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_stopped_only_for_serious_failures(self):
        import time

        session_mod = _load_in_package("session")
        errors = _load_in_package("client")

        class Kernel:
            def __init__(self):
                self.errors = [errors.CadKernelError("bad design"),
                               errors.CadKernelError("worker died", serious=True)]

            def available(self):
                return True

            def build(self, *_args):
                raise self.errors.pop(0)

            def close(self):
                pass

        session = session_mod.CadSession(kernel=Kernel())
        failed, stopped = [], []
        session.failed.connect(lambda m, t: failed.append((m, t)))
        session.stopped.connect(lambda m, t: stopped.append((m, t)))
        for tag in ("preview", "export"):
            session.request_build({}, tag=tag)
            deadline = time.monotonic() + 5
            while session.busy() and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
        self.app.processEvents()
        self.assertEqual(failed, [("bad design", "preview"), ("worker died", "export")])
        self.assertEqual(stopped, [("worker died", "export")])


@unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
class PluginKernelTest(unittest.TestCase):
    def test_build_and_step(self):
        kernel = client.CadKernel(python=_kernel_python())
        try:
            with tempfile.TemporaryDirectory() as tmp:
                reply = kernel.build(_design(), step_path=Path(tmp) / "p.step")
                self.assertGreater(reply["volume_mm3"], 0)
                self.assertTrue((Path(tmp) / "p.step").is_file())
                points, triangles, lines = client.decode_mesh(reply)
                self.assertGreater(len(triangles), 50)
        finally:
            kernel.close()


if __name__ == "__main__":
    unittest.main()

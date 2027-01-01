# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Projects: the .lyp file (cnc_ui/project.py), the recent list, the
samples, the open tabs (project_session.py), and the top bar's strip, the
Start page and ProjectController working the Design page."""

import base64
import importlib
import importlib.machinery
import importlib.util
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import project as pj  # noqa: E402
from cnc_ui.nccam import design as d  # noqa: E402
from cnc_ui.project_session import START, ProjectSession  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "builtin_plugins" / "cad_kernel"


def _app():
    return QApplication.instance() or QApplication([])


def tiny_png(width=4, height=3):
    """A real PNG (grey pixels), made without Qt."""
    raw = b"".join(b"\x00" + b"\x80" * (width * 3) for _ in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return (pj._PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _plugin(name):
    package = "cad_kernel_project_test"
    if package not in sys.modules:
        spec = importlib.machinery.ModuleSpec(package, None, is_package=True)
        spec.submodule_search_locations = [str(PLUGIN)]
        sys.modules[package] = importlib.util.module_from_spec(spec)
    return importlib.import_module(f"{package}.{name}")


class StateDir:
    """The state folder (recent list) in a temporary folder."""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ, {"LYEMNA_STATE_DIR": self._tmp.name})
        self._env.start()
        return Path(self._tmp.name)

    def __exit__(self, *exc):
        self._env.stop()
        self._tmp.cleanup()


class FileTest(unittest.TestCase):
    def _part(self):
        project = pj.new_part("Bracket")
        project.design.features.append(d.new_feature("pocket", "rect", project.design.plate))
        project.design.model3d = [{"type": "extrude", "mode": "new", "distance": 5.0}]
        project.description = "Two lines\nof notes"
        project.thumbnail = tiny_png()
        return project

    def test_round_trip_and_atomic_save(self):
        project = self._part()
        with tempfile.TemporaryDirectory() as tmp:
            path = pj.save(project, Path(tmp) / "bracket.lyp")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["bracket.lyp"])    # no temp file left
            back = pj.load(path)
        self.assertEqual(pj.to_dict(back), pj.to_dict(project))
        self.assertTrue(back.created and back.modified)
        self.assertEqual(back.thumbnail, tiny_png())
        data = pj.to_dict(back)
        self.assertEqual((data["format"], data["version"], data["kind"], data["modeling"]),
                         ("lyemna-project", 1, "part", "classic"))

    def test_save_keeps_created_and_can_skip_the_stamp(self):
        project = self._part()
        with tempfile.TemporaryDirectory() as tmp:
            pj.save(project, Path(tmp) / "a.lyp")
            created = project.created
            project.created = "2020-01-01T00:00:00Z"
            pj.save(project, Path(tmp) / "a.lyp")
            self.assertEqual(project.created, "2020-01-01T00:00:00Z")
            self.assertNotEqual(created, "")
            sample = self._part()
            pj.save(sample, Path(tmp) / "b.lyp", stamp=False)
            self.assertEqual((sample.created, sample.modified), ("", ""))

    def test_modeling(self):
        project = pj.new_part()
        self.assertEqual(pj.modeling(project), "2d")
        project.design.model3d = [{"type": "nodes", "graph": {}}, {"type": "extrude"}]
        self.assertEqual(pj.modeling(project), "nodes")
        project.design.model3d = [{"type": "extrude"}]
        self.assertEqual(pj.modeling(project), "classic")

    def test_new_part_starts_from_the_origin_planes(self):
        project = pj.new_part("Lid")
        self.assertEqual((project.name, project.design.name, project.design.base3d), ("Lid", "Lid", "empty"))

    def _refused(self, change, words):
        data = pj.to_dict(self._part())
        change(data)
        with self.assertRaises(pj.ProjectError) as caught:
            pj.from_dict(data)
        self.assertIn(words, str(caught.exception))

    def test_untrusted_files_are_refused_with_a_reason(self):
        self._refused(lambda x: x.update(format="lyemna-design"), "not a Lyemna project")
        self._refused(lambda x: x.update(version=2), "newer version")
        self._refused(lambda x: x.update(version=0), "not supported")
        self._refused(lambda x: x.update(version=True), "version")
        self._refused(lambda x: x.update(kind="assembly"), "can't open yet")
        self._refused(lambda x: x.update(kind="robot"), "Unknown project kind")
        self._refused(lambda x: x.update(view="top"), "2d or 3d")
        self._refused(lambda x: x.update(name="a\x01b"), "control characters")
        self._refused(lambda x: x.update(name="x" * 200), "too long")
        self._refused(lambda x: x.update(created="yesterday"), "date and time")
        self._refused(lambda x: x.update(app_version="1.0; rm -rf"), "app version")
        self._refused(lambda x: x["design"]["plate"].update(width=-1), "The part")
        self._refused(lambda x: x.update(design=None), "The part")
        self._refused(lambda x: x.update(thumbnail="@@@"), "preview picture")
        self._refused(lambda x: x.update(thumbnail=base64.b64encode(b"GIF89a....").decode()), "not a PNG")
        self._refused(lambda x: x.update(thumbnail=base64.b64encode(tiny_png(5000, 2)).decode()), "size")
        big = tiny_png() + b"\x00" * pj.MAX_THUMBNAIL_BYTES
        self._refused(lambda x: x.update(thumbnail=base64.b64encode(big).decode()), "preview picture")

    def test_unreadable_or_large_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.lyp"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(pj.ProjectError):
                pj.load(bad)
            big = Path(tmp) / "big.lyp"
            big.write_bytes(b" " * (pj.MAX_FILE_BYTES + 1))
            with self.assertRaises(pj.ProjectError) as caught:
                pj.load(big)
            self.assertIn("larger", str(caught.exception))
            with self.assertRaises(pj.ProjectError):
                pj.load(Path(tmp) / "missing.lyp")

    def test_design_file_opens_as_a_project(self):
        design = d.Design(name="old part")
        design.features.append(d.new_feature("hole", "circle", design.plate))
        with tempfile.TemporaryDirectory() as tmp:
            path = d.save(design, Path(tmp) / "old.lyd")
            project = pj.load(path)
        self.assertEqual((project.name, project.view, project.kind), ("old part", "2d", "part"))
        self.assertEqual(d.to_dict(project.design), d.to_dict(design))

    def test_file_name(self):
        self.assertEqual(pj.file_name("My part / v2"), "My part _ v2.lyp")
        self.assertEqual(pj.file_name("../.."), "project.lyp")


class RecentTest(unittest.TestCase):
    def test_newest_first_limited_and_only_existing(self):
        with StateDir(), tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i in range(pj.MAX_RECENT + 3):
                paths.append(pj.save(pj.new_part(f"p{i}"), Path(tmp) / f"p{i}.lyp"))
                pj.add_recent(paths[-1])
            recent = pj.load_recent()
            self.assertEqual(len(recent), pj.MAX_RECENT)
            self.assertEqual(recent[0], paths[-1].resolve())
            pj.add_recent(paths[-5])                          # again: to the top, once
            self.assertEqual(pj.load_recent()[0], paths[-5].resolve())
            self.assertEqual(len(set(pj.load_recent())), pj.MAX_RECENT)
            paths[-1].unlink()                                # gone: not listed
            self.assertNotIn(paths[-1].resolve(), pj.load_recent())
            pj.forget_recent(paths[-5])
            self.assertNotIn(paths[-5].resolve(), pj.load_recent())

    def test_damaged_list_reads_empty(self):
        with StateDir() as state:
            for text in ("{bad", "[]", '{"recent": "x"}', '{"recent": [1, "relative.lyp", "/no/such.lyp"]}'):
                (state / pj.RECENT_FILE).write_text(text, encoding="utf-8")
                self.assertEqual(pj.load_recent(), [])


class SampleTest(unittest.TestCase):
    def test_samples_load_with_a_preview(self):
        samples = {path.stem: project for path, project in pj.list_samples()}
        self.assertEqual(set(samples), {"mounting_bracket", "mounting_bracket_nodes"})
        self.assertEqual(pj.modeling(samples["mounting_bracket"]), "classic")
        self.assertEqual(pj.modeling(samples["mounting_bracket_nodes"]), "nodes")
        # The node one's sizes are User Data sliders.
        controls = samples["mounting_bracket_nodes"].design.model3d[0]["user_data"]
        self.assertIn("Width", [c["label"] for c in controls])
        self.assertTrue(all(c["kind"] == "slider" for c in controls))
        for project in samples.values():
            self.assertTrue(project.thumbnail.startswith(pj._PNG_SIGNATURE))
            self.assertEqual((project.created, project.modified), ("", ""))   # templates, not saved work
            self.assertTrue(project.description)

    def test_samples_are_what_the_plugin_makes(self):
        """The plugin's own checks pass, and the node graph compiles to the
        features saved after it (the file is in step with its graph)."""
        worker = _plugin("worker")
        node_view = _plugin("node_view")
        dn = _plugin("design_nodes")
        for path, project in pj.list_samples():
            worker.check_model3d(project.design.model3d)
        samples = dict((p.stem, x) for p, x in pj.list_samples())
        for stem in ("mounting_bracket_nodes",):
            graph = samples[stem]
            doc, _positions = node_view.load_graph(graph.design.model3d)
            self.assertEqual(dn.compile_model3d(doc), graph.design.model3d[1:], stem)
        bracket = samples["mounting_bracket"]
        kinds = [f["type"] for f in bracket.design.model3d]
        self.assertEqual(kinds, ["extrude", "fillet", "chamfer", "chamfer", "extrude", "extrude"])
        self.assertTrue(bracket.design.model3d[0]["dims"])       # a sketch with its dimensions

    def test_a_damaged_sample_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bad.lyp").write_text("{}", encoding="utf-8")
            pj.save(pj.new_part("ok"), Path(tmp) / "ok.lyp")
            self.assertEqual([p.name for p, _ in pj.list_samples(tmp)], ["ok.lyp"])


class SessionTest(unittest.TestCase):
    def test_tabs(self):
        _app()
        session = ProjectSession()
        shown = []
        session.currentChanged.connect(shown.append)
        a = session.add(pj.new_part("a"))
        b = session.add(pj.new_part("b"), Path("b.lyp"))
        session.add(pj.new_part("c"))
        self.assertEqual(session.current, START)
        session.set_current(b)
        self.assertEqual(session.document().title, "b")
        self.assertEqual(session.index_of_path("b.lyp"), b)
        session.close(a)                    # one before it: the same tab stays shown
        self.assertEqual(session.document().title, "b")
        session.close(session.current)      # the shown one: its neighbour
        self.assertEqual(session.document().title, "c")
        session.set_dirty(session.current)
        self.assertEqual(len(session.dirty_documents()), 1)
        session.close(session.current)
        self.assertEqual(session.current, START)
        self.assertEqual(shown[-1], START)
        self.assertIsNone(session.document())

    def test_open_limit(self):
        _app()
        session = ProjectSession()
        with mock.patch("cnc_ui.project_session.MAX_OPEN", 2):
            session.add(pj.new_part())
            session.add(pj.new_part())
            with self.assertRaises(pj.ProjectError):
                session.add(pj.new_part())


class ControllerTest(unittest.TestCase):
    """The strip, the Start page and the Design page together, as the main
    window wires them (no plugin: 2D only)."""

    def setUp(self):
        _app()
        from cnc_ui.design_feed import DesignFeed
        from cnc_ui.widgets.design_area import DesignArea
        from cnc_ui.widgets.design_canvas import DesignCanvas
        from cnc_ui.widgets.design_page import DesignPanel
        from cnc_ui.widgets.project_bar import ProjectBar
        from cnc_ui.widgets.project_controller import ProjectController
        from cnc_ui.widgets.start_page import StartPage

        self.state = StateDir()
        self.state.__enter__()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patches = [mock.patch.object(pj, "default_root", lambda: self.root)]
        for patch in self.patches:
            patch.start()
        self.feed = DesignFeed()
        self.session = ProjectSession()
        self.panel = DesignPanel()
        self.canvas = DesignCanvas()
        self.canvas.resize(480, 300)
        self.panel.set_canvas(self.canvas)
        self.panel.set_feed(self.feed)
        self.area = DesignArea(self.canvas)
        self.start = StartPage()
        self.bar = ProjectBar()
        self.window = None
        self.make = lambda: ProjectController(self.session, self.panel, self.area, self.canvas, self.start,
                                              self.bar, self.window, self.feed)
        self.ctl = self.make()
        from PySide6.QtWidgets import QApplication
        self._before = set(QApplication.topLevelWidgets())

    def tearDown(self):
        # The page, strip and Start page made here (and any a test made)
        # freed now: left to Python's collector, one went later, in another
        # test file's processEvents, and crashed it.
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
        for widget in (self.bar, self.start, self.area, self.panel, self.canvas,
                       *(set(QApplication.topLevelWidgets()) - self._before)):
            widget.deleteLater()
        self.feed.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()
        self.state.__exit__(None, None, None)

    def _tabs(self):
        return [self.bar.tabs.tabText(i) for i in range(self.bar.tabs.count())]

    def _module(self):
        from cnc_ui.widgets import project_controller
        return project_controller

    def test_start_page_lists_the_samples_and_new_cards(self):
        self.assertEqual(self.session.current, START)
        self.assertTrue(self.bar.start_btn.isChecked())
        self.assertEqual(len(self.start.samples_grid.cards()), 2)
        self.assertFalse(self.start.new_cards["new_assembly"].isEnabled())     # Soon
        self.assertFalse(self.start.new_cards["new_drawing"].isEnabled())
        self.assertTrue(self.start.new_cards["new"].isEnabled())
        self.assertTrue(self.start.recent_note.isVisibleTo(self.start))
        self.assertFalse(self.bar.buttons["save"].isEnabled())

    def test_new_edit_switch_save_reopen(self):
        self.start.new_cards["new"].click()
        self.assertEqual(self._tabs(), ["Untitled"])
        self.assertEqual(self.session.current, 0)
        self.panel._add("pocket")
        self.assertEqual(self._tabs(), ["Untitled *"])
        self.bar.new_btn.click()                                      # a second part
        self.assertEqual(self._tabs(), ["Untitled *", "Untitled 2"])
        self.assertEqual(self.panel.design().features, [])
        self.assertFalse(self.panel.can_undo())
        self.bar.tabs.tabBarClicked.emit(0)                           # back: its edit and Undo
        self.assertEqual(len(self.panel.design().features), 1)
        self.assertTrue(self.panel.can_undo())
        self.bar.buttons["undo"].click()
        self.assertEqual(self.panel.design().features, [])
        self.bar.buttons["redo"].click()
        self.assertEqual(len(self.panel.design().features), 1)

        with mock.patch.object(self._module(), "ask_text", lambda *a, **k: "bracket"):
            self.bar.buttons["save"].click()
        saved = self.root / "bracket.lyp"
        self.assertTrue(saved.is_file())
        self.assertEqual(self._tabs(), ["Untitled", "Untitled 2"])
        self.assertEqual(pj.load_recent(), [saved.resolve()])
        self.assertEqual(pj.load(saved).view, "2d")
        self.assertIn("bracket.lyp", self.panel._message.text())
        # Save again: no question, same file.
        self.panel._add("hole")
        with mock.patch.object(self._module(), "ask_text", side_effect=AssertionError("asked")):
            self.ctl.do("save")
        self.assertEqual(len(pj.load(saved).design.features), 2)
        # Opening the same file shows its tab instead of a second copy.
        self.ctl.select(1)
        self.ctl.open_path(str(saved))
        self.assertEqual(self.session.current, 0)
        self.assertEqual(len(self.session.documents), 2)
        self.ctl.refresh_start_page()
        self.assertEqual(len(self.start.recent_grid.cards()), 1)

    def test_rename_names_the_tab(self):
        self.ctl.new_part()
        self.panel._name.setText("Lid")
        self.panel._rename()
        self.assertEqual(self._tabs(), ["Lid *"])

    def test_close_asks_when_unsaved(self):
        module = self._module()
        self.ctl.new_part()
        self.panel._add("pocket")
        with mock.patch.object(module, "ask_choice", return_value=None):         # Cancel
            self.ctl.do("close")
        self.assertEqual(len(self.session.documents), 1)
        with mock.patch.object(module, "ask_choice", return_value="Don't Save"):
            self.ctl.do("close")
        self.assertEqual(self.session.documents, [])
        self.assertEqual(self.session.current, START)
        self.assertTrue(self.bar.start_btn.isChecked())
        # Saved projects close without a question.
        self.ctl.new_part()
        with mock.patch.object(module, "ask_choice", side_effect=AssertionError("asked")):
            self.bar.tabCloseRequested.emit(0)
        self.assertEqual(self.session.documents, [])

    def test_quit_asks_only_with_unsaved_projects(self):
        module = self._module()
        self.ctl.new_part()
        with mock.patch.object(module, "ask_confirm", side_effect=AssertionError("asked")):
            self.assertTrue(self.ctl.confirm_quit())
        self.panel._add("pocket")
        with mock.patch.object(module, "ask_confirm", return_value=False) as asked:
            self.assertFalse(self.ctl.confirm_quit())
        self.assertIn("Untitled", asked.call_args[0][2])

    def test_sample_opens_as_an_unsaved_copy(self):
        path = pj.samples_root() / "mounting_bracket.lyp"
        before = path.read_bytes()
        self.ctl.open_sample(str(path))
        doc = self.session.document()
        self.assertIsNone(doc.path)
        self.assertEqual(doc.title, "Mounting Bracket")
        self.assertEqual(len(self.panel.design().model3d), 6)
        with mock.patch.object(self._module(), "ask_text", lambda *a, **k: "my bracket"):
            self.ctl.save()
        self.assertTrue((self.root / "my bracket.lyp").is_file())
        self.assertEqual(path.read_bytes(), before)                  # the sample is untouched

    def test_import_design_file_and_step(self):
        module = self._module()
        design = d.Design(name="old")
        old = d.save(design, self.root / "old.lyd")
        with mock.patch.object(module.FileBrowserDialog, "get_open_path", return_value=old):
            self.ctl.do("import")
        self.assertEqual(self.session.document().title, "old")
        self.assertIsNone(self.session.document().path)            # Save makes a .lyp
        steps = []
        self.ctl.stepImportRequested.connect(steps.append)
        with mock.patch.object(module.FileBrowserDialog, "get_open_path", return_value=self.root / "part.STEP"):
            self.ctl.do("import")
        self.assertEqual(steps, [str(self.root / "part.STEP")])

    def test_bad_file_is_refused_and_forgotten(self):
        bad = self.root / "bad.lyp"
        bad.write_text("{}", encoding="utf-8")
        pj.add_recent(bad)
        with mock.patch.object(self._module(), "show_error") as error:
            self.ctl.open_path(str(bad))
        self.assertIn("not a Lyemna project", error.call_args[0][2])
        self.assertEqual(self.session.documents, [])
        self.assertEqual(pj.load_recent(), [])

    def test_state_survives_a_rebuilt_ui(self):
        """A theme change rebuilds the page and the controller: the open
        tabs, the edit and its Undo stay (the session outlives them)."""
        from cnc_ui.widgets.design_page import DesignPanel

        self.ctl.new_part()
        self.panel._add("pocket")
        self.ctl.stash()
        self.panel = DesignPanel()
        self.panel.set_canvas(self.canvas)
        self.ctl = self.make()
        self.assertEqual(len(self.panel.design().features), 1)
        self.assertTrue(self.panel.can_undo())
        self.assertEqual(self._tabs(), ["Untitled *"])

    def test_thumbnail_of_the_2d_drawing(self):
        self.ctl.new_part()
        self.area.resize(480, 300)
        self.area.setAttribute(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.WA_DontShowOnScreen)
        self.area.show()
        png = self.ctl.thumbnail()
        self.assertTrue(png and png.startswith(pj._PNG_SIGNATURE))
        self.area.hide()
        self.assertIsNone(self.ctl.thumbnail())                      # not on screen: none taken

    def test_file_menu_takes_the_design_views_entries(self):
        # A plugin's design view (CadDesignView) adds Export STEP… to File,
        # before Close Project; only with a project open, enabled as it says.
        from PySide6.QtWidgets import QWidget

        calls = []

        class View(QWidget):
            def file_actions(self):
                return [("Export STEP…", lambda *_: calls.append("export"), True),
                        ("Busy", lambda *_: None, False)]

        self.area.add_view(View())

        def texts():
            self.bar._fill_extra()
            return [a.text() for a in self.bar.menu.actions() if not a.isSeparator()]

        self.assertNotIn("Export STEP…", texts())          # Start page: none
        self.start.new_cards["new"].click()
        names = texts()
        self.assertLess(names.index("Save As…"), names.index("Export STEP…"))
        self.assertLess(names.index("Export STEP…"), names.index("Close Project"))
        self.assertEqual(names.count("Export STEP…"), 1)
        self.assertEqual(texts().count("Export STEP…"), 1)   # filled again, not piled up
        extra = {a.text(): a for a in self.bar._extra}
        self.assertFalse(extra["Busy"].isEnabled())
        extra["Export STEP…"].trigger()
        self.assertEqual(calls, ["export"])

    def test_png_bytes_limits(self):
        from PySide6.QtGui import QImage
        module = self._module()
        self.assertIsNone(module.png_bytes(QImage()))
        image = QImage(2000, 1000, QImage.Format_RGB888)
        image.fill(0)
        png = module.png_bytes(image)
        from PySide6.QtGui import QPixmap
        pixmap = QPixmap()
        pixmap.loadFromData(png, "PNG")
        self.assertEqual((pixmap.width(), pixmap.height()), (480, 240))


class TopBarTest(unittest.TestCase):
    def test_document_mode(self):
        _app()
        from cnc_ui.widgets.topbar import TopBarWidget
        bar = TopBarWidget()
        try:
            self.assertFalse(bar.project_bar.isVisibleTo(bar))
            self.assertTrue(bar.machine_label.isVisibleTo(bar))
            self.assertFalse(bar.home_btn.isVisibleTo(bar))
            bar.set_document_mode(True)
            self.assertTrue(bar.project_bar.isVisibleTo(bar))
            self.assertFalse(bar.machine_label.isVisibleTo(bar))
            # Start right after the Lyemna brand.
            row = bar.layout()
            self.assertIs(bar.home_btn, bar.project_bar.start_btn)
            self.assertTrue(bar.home_btn.isVisibleTo(bar))
            self.assertEqual(row.indexOf(bar.home_btn), row.indexOf(bar._brand_chip) + 1)
            # Only the version on the right: no readouts while
            # drawing a part or making a program.
            for widget in bar._status_widgets():
                self.assertFalse(widget.isVisibleTo(bar))
            # The version on the right; no machine name.
            self.assertTrue(bar.document_version_label.isVisibleTo(bar))
            self.assertFalse(bar.version_label.isVisibleTo(bar))
            self.assertIn(bar.document_version_label.text(), bar.version_label.text())
            bar.set_compact(True)                                      # portrait: still hidden
            self.assertFalse(bar.cpu_label.isVisibleTo(bar))
            bar.set_compact(False)
            bar.set_document_mode(False)
            self.assertTrue(bar.machine_label.isVisibleTo(bar))
            self.assertFalse(bar.home_btn.isVisibleTo(bar))
            self.assertFalse(bar.document_version_label.isVisibleTo(bar))
            self.assertTrue(bar.version_label.isVisibleTo(bar))
            for widget in bar._status_widgets():
                self.assertTrue(widget.isVisibleTo(bar))
        finally:
            bar.shutdown()

    def test_strip_keys(self):
        _app()
        from cnc_ui.widgets.project_bar import ProjectBar
        bar = ProjectBar()
        keys = {s.key().toString() for s in bar._keys}
        self.assertEqual(keys, {"Ctrl+N", "Ctrl+O", "Ctrl+S", "Ctrl+Shift+S", "Ctrl+W"})
        asked = []
        bar.actionRequested.connect(asked.append)
        bar.actions["open"].trigger()
        self.assertEqual(asked, ["open"])
        bar.set_tabs([("a", False), ("b" * 60, True)], 1)
        self.assertTrue(bar.tabs.tabText(1).endswith("… *"))
        self.assertTrue(bar.actions["save"].isEnabled())
        bar.set_tabs([("a", False)], -1)
        self.assertFalse(bar.actions["save"].isEnabled())
        self.assertTrue(bar.start_btn.isChecked())

    def test_browser_toggle(self):
        """The strip's pages toggle (Design's Browser): hidden until the
        main window shows it in Design, on at start, set back without a
        signal after a theme rebuild."""
        _app()
        from cnc_ui.widgets.project_bar import ProjectBar
        bar = ProjectBar()
        self.assertFalse(bar.pages_btn.isVisibleTo(bar))
        self.assertTrue(bar.pages_btn.isChecked())
        bar.show_pages_toggle(True)
        self.assertTrue(bar.pages_btn.isVisibleTo(bar))
        asked = []
        bar.pagesToggled.connect(asked.append)
        bar.pages_btn.click()
        self.assertEqual(asked, [False])
        bar.set_pages_shown(True)
        self.assertEqual(asked, [False])
        self.assertTrue(bar.pages_btn.isChecked())


if __name__ == "__main__":
    unittest.main()

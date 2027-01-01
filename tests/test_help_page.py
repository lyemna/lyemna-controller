# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Help page: startup G-code (checks, file, when it runs), the drawing
viewer (PDF / image / SVG, untrusted files) and the manual browser."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QSize, Signal  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPageSize, QPainter, QPdfWriter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import startup_gcode as sg  # noqa: E402


class _App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


class CheckLineTest(unittest.TestCase):
    def test_setup_lines_pass(self):
        for line in ("G21 G17 G90 G40 G49 G80 G94 G54", "g64 p0.02 q0.01", "G43 H1",
                     "(metric) G21", "G21 ; metric", "G59.3", "F500", "M5 M9", "M48", "G91.1",
                     "(comment only)"):
            with self.subTest(line=line):
                self.assertEqual(sg.check_line(line), line.strip())

    def test_anything_that_acts_is_refused(self):
        for line in ("G0 X10", "G1 F100", "X5", "Z-1", "A90", "M3 S1000", "M4", "M8", "M7",
                     "T1 M6", "M6", "S1000", "G28", "G30", "G38.2 Z-10", "G10 L20 P0 X0",
                     "G92 X0", "G53 G0 Z0", "G4 P1", "M2", "M30", "M0", "M62 P1", "M64 P2",
                     "o<x> call", "#1=2", "G[1]", "G64 P0.1 X1", "H1", "P1", "G21 (open",
                     "N10 G21", "G21 F0", "G21 F-5", "M49", "M50 P0", "G21\x00"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                sg.check_line(line)

    def test_text_limits_and_line_number_in_message(self):
        with self.assertRaisesRegex(ValueError, "Line 2"):
            sg.check_text("G21\nG0 X1")
        with self.assertRaises(ValueError):
            sg.check_text("\n".join(["G21"] * (sg.MAX_LINES + 1)))
        with self.assertRaises(ValueError):
            sg.check_line("G21 " + "(x)" * sg.MAX_LINE_LENGTH)
        self.assertEqual(sg.check_text("\n  \nG21\n\n"), ["G21"])

    def test_comment_lines_are_not_sent(self):
        self.assertEqual(sg.mdi_lines(["(setup)", "G21", "; note", "G90 (abs)"]), ["G21", "G90 (abs)"])


class FileTest(_App):
    def test_round_trip_and_permissions(self):
        path = self.tmp / sg.SETTINGS_FILE
        sg.save(path, sg.StartupGcode(True, ("G21", "G90")))
        self.assertEqual(sg.load(path), (sg.StartupGcode(True, ("G21", "G90")), None))
        self.assertFalse(path.stat().st_mode & stat.S_IWOTH)
        self.assertEqual(list(self.tmp.iterdir()), [path])  # no temp file left

    def test_missing_file_is_on_and_empty(self):
        self.assertEqual(sg.load(self.tmp / "none.json"), (sg.StartupGcode(), None))

    def test_bad_file_switches_off(self):
        path = self.tmp / sg.SETTINGS_FILE
        for content in ("{", "[]", json.dumps({"enabled": True, "lines": ["G0 X10"]}),
                        json.dumps({"enabled": "yes", "lines": []}), json.dumps({"lines": [1]})):
            with self.subTest(content=content):
                path.write_text(content)
                settings, problem = sg.load(path)
                self.assertFalse(settings.enabled)
                self.assertEqual(settings.lines, ())
                self.assertIn("off", problem)

    def test_save_refuses_bad_lines(self):
        with self.assertRaises(ValueError):
            sg.save(self.tmp / sg.SETTINGS_FILE, sg.StartupGcode(True, ("M3 S100",)))
        self.assertFalse((self.tmp / sg.SETTINGS_FILE).exists())


class _Bridge(QObject):
    machineOnChanged = Signal(bool)
    homedChanged = Signal(bool, bool, bool)
    interpIdleChanged = Signal(bool)

    def __init__(self, ini_path, refuse=()):
        super().__init__()
        self.ini_path = ini_path
        self.sent = []
        self._refuse = set(refuse)

    def mdi(self, line):
        if line in self._refuse:
            return False
        self.sent.append(line)
        return True


class StoreTest(_App):
    def _store(self, lines, enabled=True, refuse=()):
        from cnc_ui.startup_gcode_store import StartupGcodeStore
        sg.save(self.tmp / sg.SETTINGS_FILE, sg.StartupGcode(enabled, tuple(lines)))
        bridge = _Bridge(self.tmp / "machine.ini", refuse)
        store = StartupGcodeStore()
        store.bind(bridge)
        return store, bridge

    @staticmethod
    def _switch_on(bridge):
        bridge.interpIdleChanged.emit(True)
        bridge.machineOnChanged.emit(True)
        bridge.homedChanged.emit(True, True, True)

    def test_runs_once_when_on_homed_and_idle(self):
        store, bridge = self._store(["(setup)", "G21 G90", "G54"])
        bridge.machineOnChanged.emit(True)
        self.assertEqual(bridge.sent, [])            # not homed yet
        bridge.homedChanged.emit(True, True, False)
        self.assertEqual(bridge.sent, [])
        bridge.homedChanged.emit(True, True, True)
        self.assertEqual(bridge.sent, ["G21 G90", "G54"])
        bridge.interpIdleChanged.emit(False)          # a program runs...
        bridge.interpIdleChanged.emit(True)
        bridge.homedChanged.emit(True, True, True)    # ...or re-homing
        self.assertEqual(len(bridge.sent), 2)         # still once
        bridge.machineOnChanged.emit(False)
        self._switch_on(bridge)                       # next switch-on runs again
        self.assertEqual(len(bridge.sent), 4)

    def test_not_while_busy_or_disabled(self):
        store, bridge = self._store(["G21"])
        bridge.interpIdleChanged.emit(False)
        bridge.machineOnChanged.emit(True)
        bridge.homedChanged.emit(True, True, True)
        self.assertEqual(bridge.sent, [])
        bridge.interpIdleChanged.emit(True)
        self.assertEqual(bridge.sent, ["G21"])
        store2, bridge2 = self._store(["G21"], enabled=False)
        self._switch_on(bridge2)
        self.assertEqual(bridge2.sent, [])

    def test_refused_line_stops_the_rest(self):
        store, bridge = self._store(["G21", "G90", "G54"], refuse={"G90"})
        ran = []
        store.ran.connect(ran.append)
        self._switch_on(bridge)
        self.assertEqual(bridge.sent, ["G21"])
        self.assertEqual(len(ran), 1)

    def test_update_and_run_now(self):
        store, bridge = self._store([])
        with self.assertRaises(ValueError):
            store.update(True, "G0 X1")
        self.assertEqual(store.settings.lines, ())
        store.update(True, "G21\nG90")
        self.assertEqual(sg.load(self.tmp / sg.SETTINGS_FILE)[0].lines, ("G21", "G90"))
        self.assertFalse(store.run_now())             # machine off
        self._switch_on(bridge)
        bridge.sent.clear()
        self.assertTrue(store.run_now())
        self.assertEqual(bridge.sent, ["G21", "G90"])


class DrawingTest(_App):
    def _png(self, name="part.png", size=(40, 20)):
        image = QImage(*size, QImage.Format_RGB32)
        image.fill(QColor("white"))
        path = self.tmp / name
        image.save(str(path))
        return path

    def _pdf(self, pages=2):
        path = self.tmp / "part.pdf"
        writer = QPdfWriter(str(path))
        writer.setPageSize(QPageSize(QPageSize.A4))
        painter = QPainter(writer)
        for page in range(pages):
            if page:
                writer.newPage()
            painter.drawText(100, 100, f"Page {page + 1}")
        painter.end()
        return path

    def test_open_each_kind(self):
        from cnc_ui.widgets import drawing_viewer as dv
        png = dv.open_drawing(self._png())
        self.assertEqual(png.page_count, 1)
        self.assertEqual(png.render(0, 80).size(), QSize(80, 40))
        svg_path = self.tmp / "part.svg"
        svg_path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50">'
                            '<rect x="1" y="1" width="98" height="48" fill="none" stroke="black"/></svg>')
        svg = dv.open_drawing(svg_path)
        self.assertEqual(svg.render(0, 200).size(), QSize(200, 100))
        try:
            pdf = dv.open_drawing(self._pdf(2))
        except dv.DrawingError as exc:  # QtPdf not installed here
            self.skipTest(str(exc))
        self.assertEqual(pdf.page_count, 2)
        page = pdf.render(1, 300)
        self.assertEqual(page.width(), 300)
        self.assertAlmostEqual(page.height() / 300, 297 / 210, places=1)

    def test_sample_drawings_open(self):
        # tests/fixtures/drawings/ (tools/make_sample_drawings.py): one
        # file per supported extension, all of the same A4 landscape sheet.
        from cnc_ui import file_manager
        from cnc_ui.widgets import drawing_viewer as dv
        folder = Path(__file__).parent / "fixtures" / "drawings"
        samples = sorted(folder.glob("sample-plate.*"))
        self.assertEqual({p.suffix for p in samples},
                         set(file_manager.DRAWING_EXTENSIONS) - {".jpeg"})
        for path in samples:
            with self.subTest(path=path.name):
                try:
                    drawing = dv.open_drawing(path)
                except dv.DrawingError as exc:
                    if path.suffix == ".pdf":  # QtPdf not installed here
                        continue
                    raise
                self.assertEqual(drawing.page_count, 2 if path.suffix == ".pdf" else 1)
                self.assertAlmostEqual(drawing.aspect(0), 210 / 297, places=2)
                image = drawing.render(drawing.page_count - 1, 300)
                self.assertEqual(image.width(), 300)

    def test_refused_files(self):
        from cnc_ui.widgets import drawing_viewer as dv
        bad = self.tmp / "evil.exe"
        bad.write_bytes(b"MZ")
        broken_png = self.tmp / "broken.png"
        broken_png.write_bytes(b"not a png")
        broken_pdf = self.tmp / "broken.pdf"
        broken_pdf.write_bytes(b"%PDF-1.4 garbage")
        for path in (bad, broken_png, broken_pdf, self.tmp / "missing.png", self.tmp):
            with self.subTest(path=path.name), self.assertRaises(dv.DrawingError):
                dv.open_drawing(path)
        with mock.patch.object(dv, "MAX_FILE_BYTES", 10):
            with self.assertRaisesRegex(dv.DrawingError, "bigger"):
                dv.open_drawing(self._png("big.png"))

    def test_viewer_pages_and_zoom(self):
        from cnc_ui.widgets import drawing_viewer as dv
        viewer = dv.DrawingViewer()
        viewer.resize(800, 600)
        self.assertFalse(viewer.open_path(self.tmp / "missing.pdf"))
        self.assertTrue(viewer._message.text())
        try:
            dv.open_drawing(self._pdf(3))
        except dv.DrawingError as exc:
            self.skipTest(str(exc))
        self.assertTrue(viewer.open_path(self.tmp / "part.pdf"))
        viewer.next_page()
        viewer.next_page()
        viewer.next_page()          # stays on the last
        self.assertEqual(viewer.page, 2)
        viewer.previous_page()
        self.assertEqual(viewer.page, 1)
        for _ in range(30):
            viewer.zoom_in()
        self.assertEqual(viewer.zoom, dv.ZOOM_MAX)
        self.assertLessEqual(viewer._canvas.pixmap().width(), dv.MAX_RENDER_WIDTH)
        viewer.fit()
        self.assertEqual(viewer.zoom, 1.0)


class ManualTest(_App):
    def test_chapters_follow_the_readme(self):
        from cnc_ui.widgets import help_page as hp
        (self.tmp / "README.md").write_text(
            "# Manual\n\n1. [Start](start.md)\n2. [Missing](missing.md)\n3. [Start again](start.md#top)\n"
            "4. [Code](code.md)\n")
        (self.tmp / "start.md").write_text("# Getting started\n\nPress Play.\n")
        (self.tmp / "code.md").write_text("Words only, no title.\n")
        chapters = hp.manual_chapters(self.tmp)
        self.assertEqual([t for t, _p in chapters], ["Manual", "Getting started", "Code"])

    def test_real_manual_and_search(self):
        from cnc_ui.widgets import help_page as hp
        chapters = hp.manual_chapters()
        self.assertGreater(len(chapters), 5)
        names = [p.name for _t, p in chapters]
        self.assertEqual(names[0], "README.md")
        for expected in ("getting-started.md", "help.md", hp.GCODE_REFERENCE, "troubleshooting.md"):
            self.assertIn(expected, names)
        browser = hp.DocBrowser(chapters)
        browser.search_field.setText("G38.2")       # only in the G-code reference
        self.assertTrue(browser.find_next())
        self.assertEqual(browser.current_path().name, hp.GCODE_REFERENCE)
        browser.search_field.setText("zzz-not-in-any-chapter")
        self.assertFalse(browser.find_next())

    def test_links_stay_in_the_manual(self):
        from PySide6.QtCore import QUrl

        from cnc_ui.widgets import help_page as hp
        browser = hp.DocBrowser(hp.manual_chapters())
        start = browser.current_path()
        browser._on_link(QUrl("../../cnc_ui/theme.py"))
        browser._on_link(QUrl("../dev/zones.md"))
        self.assertEqual(browser.current_path(), start)
        browser._on_link(QUrl("getting-started.md"))
        self.assertEqual(browser.current_path().name, "getting-started.md")

    def test_every_image_and_link_in_the_manual_exists(self):
        import re

        from cnc_ui.widgets import help_page as hp
        for path in sorted(hp.DOCS_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)\s#]+)(?:#[^)]*)?\)", text):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                with self.subTest(doc=path.name, target=target):
                    self.assertTrue((path.parent / target).exists())


class HelpPageTest(_App):
    def test_tabs_and_binding(self):
        from cnc_ui.startup_gcode_store import StartupGcodeStore
        from cnc_ui.widgets.help_page import HelpPage
        page = HelpPage()
        self.assertEqual([page.tabText(i) for i in range(page.count())],
                         ["Manual", "G-code", "Drawings", "Startup G-code", "About"])
        bridge = _Bridge(self.tmp / "machine.ini")
        store = StartupGcodeStore()
        store.bind(bridge)
        page.bind(SimpleNamespace(ini_path=bridge.ini_path), store)
        panel = page.startup
        panel.editor.setPlainText("G0 X10")
        self.assertFalse(panel.save())
        self.assertIn("Not saved", panel.message.text())
        panel.editor.setPlainText("G21\nG90")
        self.assertTrue(panel.save())
        self.assertEqual(store.settings.lines, ("G21", "G90"))


class CornerTest(_App):
    def setUp(self):
        super().setUp()
        from cnc_ui import gcode_editor_config as cfg
        saved = {}
        for name, fake in (("load_zoom", lambda view: saved.get(view, 100)),
                           ("save_zoom", lambda view, v: saved.__setitem__(view, v))):
            patch = mock.patch.object(cfg, name, side_effect=fake)
            patch.start()
            self.addCleanup(patch.stop)
        self.saved = saved

    def test_zoom_scales_both_documents(self):
        from PySide6.QtCore import Qt

        from cnc_ui.widgets.help_page import HelpPage
        page = HelpPage()
        self.assertIsNotNone(page.cornerWidget(Qt.TopRightCorner))
        page.zoom_bar._slider.setValue(150)
        for doc in (page.manual, page.gcode):
            self.assertIn("font-size: 21.0px", doc.browser.styleSheet())
        self.assertEqual(self.saved["help"], 150)

    def test_slider_zooms_the_drawing_on_its_tab(self):
        from cnc_ui.widgets import drawing_viewer as dv
        from cnc_ui.widgets.help_page import HelpPage
        page = HelpPage()
        page.resize(840, 700)
        page.zoom_bar._slider.setValue(150)
        sample = Path(__file__).parent / "fixtures" / "drawings" / "sample-plate.png"
        self.assertTrue(page.drawings.open_path(sample))

        page.setCurrentWidget(page.drawings)
        slider = page.zoom_bar._slider
        self.assertEqual((slider.minimum(), slider.maximum()),
                         (round(dv.ZOOM_MIN * 100), round(dv.ZOOM_MAX * 100)))
        self.assertEqual(slider.value(), 100)          # opened at Fit
        slider.setValue(200)
        self.assertEqual(page.drawings.zoom, 2.0)
        self.assertEqual(self.saved["help"], 150)       # the text size is untouched
        page.drawings.fit()                             # the viewer's Fit moves the slider
        self.assertEqual(slider.value(), 100)
        self.assertEqual(page.zoom_bar._value_label.text(), "100%")

        page.setCurrentWidget(page.startup)             # nothing to zoom there
        self.assertTrue(page.zoom_bar.isHidden())
        page.setCurrentWidget(page.manual)              # back to the text size
        self.assertFalse(page.zoom_bar.isHidden())
        self.assertEqual((slider.minimum(), slider.value()), (50, 150))
        self.assertEqual(page.drawings.zoom, 1.0)

    def test_fullscreen_button_and_main_window(self):
        from cnc_ui import main_window as mw
        from cnc_ui.widgets.help_page import HelpPage
        page = HelpPage()
        seen = []
        page.fullscreenToggled.connect(seen.append)
        page.set_fullscreen(True)
        page.set_fullscreen(False)
        self.assertEqual(seen, [True, False])

        from PySide6.QtWidgets import QWidget
        window = SimpleNamespace(topbar=QWidget(), sidebar=QWidget(), left_container=QWidget(),
                                 right_container=QWidget(), _kiosk=False,
                                 _split=None, _keyboard_mode="shown")
        # Back from fullscreen, the column's usual width (on a real window
        # in a splitter: see test_keyboard_mode).
        window._apply_pages_width = lambda: window.right_container.setFixedWidth(mw._RIGHT_COLUMN_WIDTH)
        for w in (window.topbar, window.sidebar, window.left_container):
            w.setVisible(True)
        window.right_container.setFixedWidth(mw._RIGHT_COLUMN_WIDTH)
        mw.CncMainWindow._set_help_fullscreen(window, True)
        self.assertTrue(window.topbar.isHidden() and window.sidebar.isHidden() and window.left_container.isHidden())
        self.assertGreater(window.right_container.maximumWidth(), mw._RIGHT_COLUMN_WIDTH)
        mw.CncMainWindow._set_help_fullscreen(window, False)
        self.assertFalse(window.left_container.isHidden())
        self.assertEqual(window.right_container.maximumWidth(), mw._RIGHT_COLUMN_WIDTH)

        # Portrait kiosk: the pages already span the window; only the
        # other parts hide, and no landscape column width is forced.
        window._kiosk = True
        window.right_container.setMaximumWidth(16777215)
        mw.CncMainWindow._set_help_fullscreen(window, True)
        self.assertTrue(window.left_container.isHidden())
        mw.CncMainWindow._set_help_fullscreen(window, False)
        self.assertFalse(window.left_container.isHidden())
        self.assertEqual(window.right_container.maximumWidth(), 16777215)


if __name__ == "__main__":
    unittest.main()

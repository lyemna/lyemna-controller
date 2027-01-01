# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""hal_syntax (no Qt) and the HAL page's "HAL text" tab: the open HAL file
as coloured, read-only text that follows the graph's edits."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui import hal_syntax  # noqa: E402


def _cats(line):
    return [(line[s:s + n], c) for s, n, c in hal_syntax.tokens(line)]


class TokenTest(unittest.TestCase):
    def test_net(self):
        self.assertEqual(_cats("net lamp toggle.0.out => halui.machine.on  # on"), [
            ("net", "command"), ("lamp", "signal"), ("toggle.0.out", "pin"), ("=>", "arrow"),
            ("halui.machine.on", "pin"), ("# on", "comment")])

    def test_load_and_addf(self):
        self.assertEqual(_cats("loadrt toggle count=2"), [
            ("loadrt", "command"), ("toggle", "module"), ("count", "option"), ("2", "number")])
        self.assertEqual(_cats("loadusr -W halui"), [
            ("loadusr", "command"), ("-W", "option"), ("halui", "module")])
        self.assertEqual(_cats("addf toggle.0 servo-thread"), [
            ("addf", "command"), ("toggle.0", "pin"), ("servo-thread", "thread")])

    def test_values_and_ini(self):
        self.assertEqual(_cats("setp pid.x.Pgain [JOINT_0]P"), [
            ("setp", "command"), ("pid.x.Pgain", "pin"), ("[JOINT_0]P", "ini")])
        self.assertEqual(_cats("sets start 0"), [("sets", "command"), ("start", "signal"), ("0", "number")])
        self.assertEqual(_cats("setp a.b TRUE"), [("setp", "command"), ("a.b", "pin"), ("TRUE", "number")])
        self.assertEqual(_cats("setp a.b -1.5e3"), [("setp", "command"), ("a.b", "pin"), ("-1.5e3", "number")])

    def test_comments(self):
        self.assertEqual(_cats("# all a comment"), [("# all a comment", "comment")])
        self.assertEqual(_cats("   "), [])
        # A # inside a word is not a comment (HAL only reads one at a word's start).
        self.assertEqual(_cats("net a#b x.y"), [("net", "command"), ("a#b", "signal"), ("x.y", "pin")])
        # An unknown first word is not a command.
        self.assertEqual(_cats("foo x.y"), [("x.y", "pin")])

    def test_every_category_has_a_theme_colour(self):
        from cnc_ui.theme import PALETTES
        for palette in PALETTES.values():
            for key in hal_syntax.CATEGORY_COLORS.values():
                self.assertIn(key, palette.syntax)

    def test_long_line(self):
        line = "net s " + "a.b " * 5000
        for start, length, _c in hal_syntax.tokens(line):
            self.assertLessEqual(start + length, hal_syntax.MAX_LINE)

    def test_lines_naming_and_changes(self):
        lines = ["loadrt toggle count=1", "addf toggle.0 servo-thread",
                 "net lamp toggle.0.out => x.y", "net other a.b => toggle.0.in", "# toggle.0.out"]
        self.assertEqual(hal_syntax.lines_naming(lines, "toggle.0", "node"), [1, 2, 3])
        self.assertEqual(hal_syntax.lines_naming(lines, "toggle.0.out", "pin"), [2])
        self.assertEqual(hal_syntax.lines_naming(lines, "lamp", "signal"), [2])
        self.assertEqual(hal_syntax.lines_naming(lines, "", "signal"), [])
        self.assertEqual(hal_syntax.changed_lines(lines, lines), set())
        now = lines[:2] + ["net lamp toggle.0.out => z.w"] + lines[3:] + ["setp x.y 1"]
        self.assertEqual(hal_syntax.changed_lines(lines, now), {2, 5})
        self.assertEqual(hal_syntax.changed_lines([], ["a", "b"]), {0, 1})


class TextTabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_text_tab_follows_the_graph(self):
        from PySide6.QtCore import QObject, Signal
        from cnc_ui import interface_config
        from cnc_ui.widgets import hal_nodes_page as hp

        saved = []
        self.addCleanup(setattr, interface_config, "save_hal_text_panel", interface_config.save_hal_text_panel)
        interface_config.save_hal_text_panel = saved.append
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "toggle_demo" / "toggle_demo.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            canvas = HalNodeCanvas()
            canvas.resize(900, 700)
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            page.open_file(Path(tmp) / "toggle_demo.hal")
            view = page.text_view
            # The graph tab bar's toggle shows it (left of the graph), remembered.
            page.graph_tabs.text_btn.setChecked(True)
            self.assertTrue(page._text_shown)
            self.assertEqual(saved, [True])
            text = (Path(tmp) / "toggle_demo.hal").read_text(encoding="utf-8")
            self.assertEqual(view.editor.toPlainText(), text.rstrip("\n"))
            self.assertTrue(view.editor.isReadOnly())
            self.assertFalse(view.files.isVisibleTo(view))          # one file: no chooser
            self.assertIn("saved", view.state.text())
            self.assertEqual(view.editor.changed, set())

            # Selecting a node marks its lines and shows them.
            canvas.select("node", "toggle.0")
            lines = text.splitlines()
            self.assertTrue(view.editor.marked)
            for i in view.editor.marked:
                self.assertIn("toggle.0", lines[i])
            canvas.select("node", "sig:lamp")                      # an Output: its signal
            self.assertTrue(all("lamp" in lines[i] for i in view.editor.marked))

            # An edit on the graph shows at once, as not saved.
            pin = next(iter(page._doc.graph().nodes["sig:button"].pins.values())).name
            page._value_edited(pin, "1")
            self.assertIn("Not saved", view.state.text())
            self.assertTrue(view.editor.changed)
            self.assertEqual(view.editor.toPlainText(), "\n".join(page._doc.files[0].lines))

            # The machine: several files, a chooser; a selection in another
            # file switches to it.
            page.open_machine()
            self.assertTrue(view.files.isVisibleTo(view))
            self.assertEqual(view.files.count(), len(page._doc.files))
            canvas.grab()

    def test_wire_dropped_on_empty_graph_adds_a_wired_node(self):
        """A wire from a pin let go on empty graph: a menu of the nodes
        that take it; the one picked is added there, wired, one Undo."""
        from PySide6.QtCore import QObject, QPointF, Signal
        from cnc_ui import hal_catalog
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        self.assertEqual(hal_catalog.landing_pin("and2", "bit", "in"), "in0")
        self.assertEqual(hal_catalog.landing_pin("scale", "bit", "in"), None)
        self.assertEqual(hal_catalog.landing_pin("comp", "float", "out"), None)
        self.assertEqual(hal_catalog.landing_pin("conv_float_s32", None, "out"), "out")

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "toggle_demo" / "toggle_demo.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            canvas = HalNodeCanvas()
            canvas.resize(1200, 800)
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            page.open_file(Path(tmp) / "toggle_demo.hal")
            text_before = list(page._doc.files[0].lines)

            # From toggle.0.out (a bit output): Output (bit), and only the
            # categories with a bit input (no Compare: its inputs are float).
            menu = canvas._wire_drop_menu("toggle.0.out", QPointF(10, 10), QPointF(600, 500))
            self.assertIsNotNone(canvas._pending_wire)
            labels = [a.text() for a in menu.actions()]
            self.assertIn("Output (bit)", labels)
            self.assertIn("Logic", labels)
            self.assertNotIn("Compare", labels)
            from PySide6.QtWidgets import QMenu
            logic = next(m for m in menu.findChildren(QMenu) if m.title() == "Logic")
            and2 = next(a for a in logic.actions() if a.text().startswith("and2"))
            menu.close()
            self.assertIsNone(canvas._pending_wire)
            and2.trigger()

            graph = page._doc.graph()
            self.assertIn("and2.0", graph.nodes)
            self.assertEqual(graph.pins["and2.0.in0"].signal, graph.pins["toggle.0.out"].signal)
            self.assertIn("and2.0", canvas.layout()["positions"])
            page._doc.undo()                                  # both at once
            self.assertEqual(page._doc.files[0].lines, text_before)

            # From toggle.0.debounce (a u32 input): only an Input (u32).
            menu = canvas._wire_drop_menu("toggle.0.debounce", QPointF(10, 10), QPointF(100, 500))
            labels = [a.text() for a in menu.actions() if a.text()]
            self.assertEqual([t for t in labels if not t.startswith("Add a node")], ["Input (u32)"])
            menu.close()
            next(a for a in menu.actions() if a.text() == "Input (u32)").trigger()
            pin = page._doc.graph().pins["toggle.0.debounce"]
            self.assertIsNotNone(pin.signal)
            self.assertTrue(pin.signal.startswith("input-u32"))

    def test_monitor_on_an_output_without_a_reader(self):
        """A Monitor straight on an output: an unwired output goes on a
        signal of its own (one net line), the Monitor takes its type; a
        wire dropped on an empty Monitor connects it; an unwired input
        offers none (it has no value)."""
        from PySide6.QtCore import QObject, QPointF, Signal
        from cnc_ui import hal_graph
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "toggle_demo" / "toggle_demo.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            canvas = HalNodeCanvas()
            canvas.resize(1200, 800)
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            page.open_file(Path(tmp) / "toggle_demo.hal")
            page._add_component("not", 400, 400)
            self.assertIsNone(page._doc.graph().pins["not.0.out"].signal)

            # Drop menu from the unwired output: Monitor first.
            menu = canvas._wire_drop_menu("not.0.out", QPointF(10, 10), QPointF(700, 400))
            menu.close()
            next(a for a in menu.actions() if a.text() == "Monitor").trigger()
            graph = page._doc.graph()
            sig = graph.pins["not.0.out"].signal
            self.assertEqual(sig, "not-0-out")
            self.assertEqual(graph.signals[sig].type, "bit")
            self.assertEqual(canvas.layout()["monitors"][-1]["signal"], sig)
            self.assertIn(f"net {sig} not.0.out", page._doc.files[0].lines)

            # Run: the monitored output has a value (not of 0 = 1).
            values = hal_graph.HalSimulator(graph).step()
            self.assertIn(sig, values)

            # An empty Monitor; a wire from an Input node's pin dropped on it.
            canvas.add_monitor("", QPointF(900, 100))
            index = len(canvas.layout()["monitors"]) - 1
            self.assertEqual(canvas.layout()["monitors"][index]["signal"], "")
            self.assertEqual(hal_graph.clean_layout(canvas.layout())["monitors"][index]["signal"], "")
            pin = next(iter(graph.nodes["sig:button"].pins.values())).name
            before = list(page._doc.files[0].lines)
            canvas.monitorRequested.emit(pin, index, 0.0, 0.0)
            self.assertEqual(canvas.layout()["monitors"][index]["signal"], "button")
            self.assertEqual(page._doc.files[0].lines, before)        # on a signal already: no edit

            # An unwired input: no Monitor offered, and refused if asked.
            menu = canvas._wire_drop_menu("toggle.0.debounce", QPointF(10, 10), QPointF(100, 500))
            menu.close()
            self.assertNotIn("Monitor", [a.text() for a in menu.actions()])
            with self.assertRaises(hal_graph.HalEditError):
                page._doc.signal_for("toggle.0.debounce")
            canvas.grab()

    def test_select_on_delete_several_and_stale_monitors(self):
        """Select is on by default; Delete on several nodes removes them
        all after one question, one Undo; a Monitor whose signal is gone
        (Undo, or a signal never saved) leaves the layout."""
        from unittest import mock
        from PySide6.QtCore import QObject, QPointF, Signal
        from cnc_ui import hal_graph
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "toggle_demo" / "toggle_demo.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            canvas = HalNodeCanvas()
            canvas.resize(1200, 800)
            self.assertTrue(canvas._select_btn.isChecked())
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            page.open_file(Path(tmp) / "toggle_demo.hal")
            before = list(page._doc.files[0].lines)

            # A Monitor on a new signal; Undo takes the signal: the Monitor goes.
            page._add_component("not", 400, 400)
            page._monitor_pin("not.0.out", -1, 700, 400)
            canvas.add_monitor("", QPointF(900, 100))          # an empty one stays
            self.assertEqual([m["signal"] for m in canvas.layout()["monitors"]], ["not-0-out", ""])
            page._doc.undo()
            page._refresh()
            self.assertEqual([m["signal"] for m in canvas.layout()["monitors"]], [""])
            page._doc.undo()
            page._refresh()
            self.assertEqual(page._doc.files[0].lines, before)

            # Two nodes selected, Delete: one question, both gone, one Undo.
            canvas.select("node", "toggle.0")
            canvas._multi |= {"toggle.1"}
            # toggle.0 is selected first: it is removed after toggle.1 (HAL
            # numbers count= instances, only the last can go).
            with mock.patch.object(hp, "ask_confirm", return_value=True) as ask, \
                    mock.patch.object(hp, "show_warning") as warn:
                canvas._delete_selected()
            self.assertEqual(ask.call_count, 1)
            warn.assert_not_called()
            graph = page._doc.graph()
            self.assertNotIn("toggle.0", graph.nodes)
            self.assertNotIn("toggle.1", graph.nodes)
            page._doc.undo()
            self.assertEqual(page._doc.files[0].lines, before)

            # Cancel removes nothing.
            page._refresh()
            canvas.select("node", "toggle.0")
            canvas._multi |= {"toggle.1"}
            with mock.patch.object(hp, "ask_confirm", return_value=False):
                canvas._delete_selected()
            self.assertIn("toggle.0", page._doc.graph().nodes)
            # The empty Monitor survives saving (snapped to the grid).
            self.assertEqual([m["signal"] for m in hal_graph.clean_layout(canvas.layout())["monitors"]], [""])

    def test_panel_on_screen_fits_the_next_selection(self):
        """Another node tapped while the panel is on screen: its VALUES
        rows count in the panel's height (they were cut off, as Qt shows
        widgets added to a visible panel only at the next event)."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget
        from cnc_ui.widgets.hal_selection_panel import HalSelectionPanel

        host = QWidget()
        host.resize(900, 900)
        host.setAttribute(Qt.WA_DontShowOnScreen)
        panel = HalSelectionPanel(host)
        host.show()
        self.addCleanup(host.close)
        panel.set_content("a", "first")
        panel.add_value("a.in", "in", "0", True, lambda *_: None)
        panel.relayout()
        panel.clear()
        panel.set_content("b", "Input: a signal\nIn x.hal\n1 pins")
        for i in range(3):
            panel.add_value(f"b.p{i}", f"p{i}", "1", True, lambda *_: None)
        panel.relayout()
        for i in range(3):
            self.assertTrue(panel.value_field(f"b.p{i}").isVisible())
        body = panel._scroll.widget()
        self.assertGreaterEqual(panel._scroll.minimumHeight(), 3 * 34)
        self.assertGreaterEqual(panel._scroll.minimumHeight(), body.sizeHint().height())

    def test_selection_panel_and_values(self):
        """The selection floats over the graph with its VALUES: a field per
        unwired input (Enter sets it, checked against the type), the signal
        of a wired pin; hidden with nothing selected; ✕ clears."""
        from PySide6.QtCore import QObject, Signal
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "toggle_demo" / "toggle_demo.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            canvas = HalNodeCanvas()
            canvas.resize(1200, 800)
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            panel = page.selection_panel
            self.assertIs(panel.parentWidget(), canvas)
            page.open_file(Path(tmp) / "toggle_demo.hal")
            canvas.select(None, None)
            self.assertFalse(panel.isVisibleTo(canvas))
            canvas.select("node", "toggle.0")
            self.assertTrue(panel.isVisibleTo(canvas))
            self.assertEqual(panel.title.text(), "toggle.0")
            # In the top-right corner, under the toolbar, inside the canvas.
            self.assertGreater(panel.y(), canvas._bar.y() + canvas._bar.height() - 1)
            self.assertLessEqual(panel.x() + panel.width(), canvas.width())
            # toggle.0.in is on `button`: no field; debounce is free: a field.
            self.assertIsNone(panel.value_field("toggle.0.in"))
            field = panel.value_field("toggle.0.debounce")
            self.assertIsNotNone(field)
            field.setText("abc")
            field.returnPressed.emit()
            self.assertEqual(page._doc.changed_files(), [])         # refused, marked
            self.assertIn("Not a number", panel.value_field("toggle.0.debounce").toolTip())
            panel.value_field("toggle.0.debounce").setText("5")
            panel.value_field("toggle.0.debounce").returnPressed.emit()
            self.assertIn("setp toggle.0.debounce 5", page._doc.text(0))
            self.assertEqual(panel.value_field("toggle.0.debounce").text(), "5")
            panel.closeRequested.emit()
            self.assertEqual(canvas.selected(), (None, None))
            self.assertFalse(panel.isVisibleTo(canvas))

    def test_long_wire_is_easy_to_tap(self):
        """A tap anywhere along a long wire picks it (it was tested at 41
        points: ~30 px apart on a long wire, so taps between them missed)."""
        from PySide6.QtCore import QPointF
        from cnc_ui import hal_graph
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        lines = ["loadrt and2 count=1", "net far and2.0.out => halui.program.run"]
        graph = hal_graph.build_graph([hal_graph.HalFile("", "t.hal", "file", lines)])
        canvas = HalNodeCanvas()
        canvas.resize(2600, 900)
        canvas.set_graph(graph)
        canvas.place("and2.0", 0, 0)
        canvas.place("halui.program", 2400, 300)
        canvas.set_graph(graph)
        canvas._zoom, canvas._pan = 1.0, QPointF(0, 0)
        routes = [r for r in canvas._routes() if r[0] == "far"]
        self.assertTrue(routes)
        self.assertGreater(routes[0][2].length(), 2000)       # a long wire
        path = routes[0][2]
        missed = 0
        for i in range(200):
            point = canvas._to_px(path.pointAtPercent((i + 0.5) / 200))
            if canvas._wire_at(QPointF(point.x(), point.y() + 3)) is None:
                missed += 1
        self.assertEqual(missed, 0)
        self.assertIsNone(canvas._wire_at(QPointF(1200, 850)))  # far from it


if __name__ == "__main__":
    unittest.main()

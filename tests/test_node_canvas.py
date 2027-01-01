# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The generic node graph (cnc_ui/node_graph.py) and canvas
(widgets/node_canvas.py): usable without HAL, and the HAL section built
on them unchanged (hal_graph / hal_node_canvas keep their names)."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from cnc_ui import hal_graph, node_graph  # noqa: E402


def _design_graph():
    """A graph that is not HAL: Number -> Rectangle -> Extrude."""
    g = node_graph.Graph()

    def node(name, comp, pins):
        n = node_graph.Node(name=name, comp=comp)
        for short, kind, direction in pins:
            full = f"{name}.{short}"
            pin = node_graph.Pin(name=full, node=name, short=short, type=kind, dir=direction, sure=True)
            n.pins[short] = pin
            g.pins[full] = pin
        g.nodes[name] = n

    node("width", "number", [("value", "number", "out")])
    node("rect", "rectangle", [("width", "number", "in"), ("height", "number", "in"), ("profile", "profile", "out")])
    node("extrude", "extrude", [("profile", "profile", "in"), ("distance", "number", "in"), ("body", "body", "out")])
    for sig, pins, kind in (("w", ["width.value", "rect.width"], "number"),
                            ("p", ["rect.profile", "extrude.profile"], "profile")):
        g.signals[sig] = node_graph.Signal(name=sig, type=kind, pins=pins)
        for full in pins:
            g.pins[full].signal = sig
    return g


class NodeGraphTest(unittest.TestCase):
    def test_hal_graph_uses_the_generic_code(self):
        # The same objects under the old names: nothing else had to change.
        for name in ("Pin", "Node", "Signal", "card_node", "cards", "auto_layout", "container_ports",
                     "SIG_PREFIX", "MAX_INSTANCES", "LAMP_COLORS"):
            self.assertIs(getattr(hal_graph, name), getattr(node_graph, name), name)
        self.assertTrue(issubclass(hal_graph.HalGraph, node_graph.Graph))

    def test_layout_by_flow_without_hal(self):
        g = _design_graph()
        self.assertEqual(sorted(g.wires()), [("p", "rect.profile", "extrude.profile"),
                                             ("w", "width.value", "rect.width")])
        sizes = {name: (200.0, 80.0) for name in g.nodes}
        pos = node_graph.auto_layout(g, sizes)
        # Writers left of their readers.
        self.assertLess(pos["width"][0], pos["rect"][0])
        self.assertLess(pos["rect"][0], pos["extrude"][0])
        positions, groups = node_graph.group_layout(g, sizes, family_of=lambda n: (n.comp, n.comp.title()))
        self.assertEqual(sorted(gr["title"] for gr in groups), ["Extrude", "Number", "Rectangle"])
        self.assertEqual(set(positions), set(g.nodes))
        # With no families given: by the name's first part.
        _positions, groups = node_graph.group_layout(g, sizes)
        self.assertEqual(sorted(gr["title"] for gr in groups), ["extrude", "rect", "width"])


class NodeCanvasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _canvas(self):
        from cnc_ui.widgets.node_canvas import NodeCanvas

        class DesignCanvas(NodeCanvas):
            TYPE_COLORS = {"number": "#5ec26a", "profile": "#4fb3d9", "body": "#e8a37c"}

        canvas = DesignCanvas()
        canvas.resize(900, 600)
        canvas.set_graph(_design_graph())
        return canvas

    def test_draws_and_lays_out_a_graph_that_is_not_hal(self):
        canvas = self._canvas()
        canvas.auto_arrange(emit=False)
        canvas.fit()
        self.assertFalse(canvas.grab().isNull())
        self.assertEqual(canvas.type_color("profile").name(), "#4fb3d9")
        self.assertEqual(canvas.type_color("nothing").name().lower(),
                         canvas.UNKNOWN_TYPE_COLOR.lower())
        # The details box: the node's type, its family (no HAL catalog).
        canvas.select("node", "rect")
        lines = dict(canvas.info_lines())
        self.assertEqual((lines["Is"], lines["Family"]), ("rectangle", "rect"))
        self.assertEqual(canvas.node_icon_key(canvas._graph.nodes["rect"]), "glyph:rect")

    def test_menus_have_no_hal_entries(self):
        canvas = self._canvas()
        menu = QMenu()
        canvas._fill_add_menu(menu, QPointF(0, 0))
        texts = [a.text() for a in menu.actions() if a.text()]
        self.assertIn("Arrange", texts)
        for hal_only in ("Nodes Commander…", "Add Input", "Add Component", "New Monitor"):
            self.assertNotIn(hal_only, texts)
        drop = canvas._wire_drop_menu("rect.profile", QPointF(0, 0), QPointF(100, 100))
        self.assertEqual([a.text() for a in drop.actions() if a.text()], ["Add a node wired to profile"])
        drop.close()

    def test_values_and_requests_stay_generic(self):
        canvas = self._canvas()
        self.assertEqual(canvas.check_value("number", " 80 "), "80")
        with self.assertRaises(ValueError):
            canvas.check_value("number", "")
        asked = []
        canvas.connectRequested.connect(lambda a, b: asked.append((a, b)))
        canvas.connectRequested.emit("width.value", "rect.height")
        self.assertEqual(asked, [("width.value", "rect.height")])

    def test_hal_canvas_is_the_generic_one_with_hal_hooks(self):
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas
        from cnc_ui.widgets.node_canvas import NodeCanvas

        self.assertTrue(issubclass(HalNodeCanvas, NodeCanvas))
        canvas = HalNodeCanvas()
        self.assertTrue(canvas.MONITORS)
        self.assertEqual(canvas.empty_layout(), hal_graph.clean_layout({}))
        menu = QMenu()
        canvas._fill_add_menu(menu, QPointF(0, 0))
        texts = [a.text() for a in menu.actions() if a.text()]
        for hal_entry in ("Nodes Commander…", "Add Input", "Add Output", "Add Component", "New Monitor"):
            self.assertIn(hal_entry, texts)
        with self.assertRaises(ValueError):
            canvas.check_value("bit", "maybe")

    def test_pan_button_is_select_off(self):
        """The Pan button beside − + Fit and View ▾ › Select are one
        choice: a drag on empty space pans or selects."""
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        canvas = HalNodeCanvas()
        self.assertFalse(canvas.pan_mode())
        self.assertTrue(canvas._select_btn.isChecked())
        canvas._pan_btn.click()
        self.assertTrue(canvas.pan_mode())
        self.assertFalse(canvas._select_btn.isChecked())
        canvas._select_btn.setChecked(True)
        self.assertFalse(canvas.pan_mode())

    def test_details_box_follows_its_view_entry(self):
        """View ▾ › Details: off, no details box even with a node selected;
        the HAL graph starts with the map and the details shown."""
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        canvas = HalNodeCanvas()
        canvas.resize(800, 500)
        self.assertTrue(canvas.map_shown())
        self.assertTrue(canvas.details_shown())
        canvas.info_lines = lambda: [("", "1 node(s)"), ("Name", "and2.0")]
        self.assertIsNotNone(canvas._info_rect())
        canvas.set_details_shown(False)
        self.assertIsNone(canvas._info_rect())
        self.assertIn("Details", [a.text() for a in canvas._view_menu.actions()])


if __name__ == "__main__":
    unittest.main()

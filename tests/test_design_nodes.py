# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The part as a graph of nodes (CAD Kernel plugin, design_nodes.py,
experimental): node types, wires, values, checks, saving, and the graph
the node canvas draws."""

import importlib
import os
import sys
import types
import unittest
from unittest import mock

import numpy as np

from PySide6.QtCore import QPointF, Qt
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Plugins made here open no Claude Code link (a running controller's socket).
os.environ["LYEMNA_DESIGN_LINK"] = "0"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PLUGIN = ROOT / "builtin_plugins" / "cad_kernel"


def _module(name):
    """A module of the plugin folder, loaded as a package (relative imports)."""
    package = "cad_kernel_testpkg"
    if package not in sys.modules:
        pkg = types.ModuleType(package)
        pkg.__path__ = [str(PLUGIN)]
        sys.modules[package] = pkg
    return importlib.import_module(f"{package}.{name}")


dn = _module("design_nodes")

# Plane XY -> Sketch -> Rectangle -> Circle -> Extrude -> Part, a Number
# wired into the rectangle's width.
CHAIN = (("plane_xy1.plane", "sketch1.plane"), ("sketch1.sketch", "rectangle1.sketch"),
         ("rectangle1.result", "circle1.sketch"), ("circle1.result", "extrude1.sketch"),
         ("extrude1.body", "part1.body"), ("number1.out", "rectangle1.width"))


def _block():
    d = dn.DesignNodes()
    for kind in ("plane_xy", "sketch", "rectangle", "circle", "extrude", "part", "number"):
        d.add_node(kind)
    for a, b in CHAIN:
        d.connect(a, b)
    return d


class DesignNodesTest(unittest.TestCase):
    def test_catalog_is_consistent(self):
        for name, spec in dn.CATALOG.items():
            self.assertIn(spec.category, dn.CATEGORIES, name)
            shorts = [p.name for p in spec.inputs + spec.outputs]
            self.assertEqual(len(shorts), len(set(shorts)), name)       # one name, one pin
            for port in spec.inputs + spec.outputs:
                self.assertIn(port.type, dn.PORT_TYPES, (name, port.name))
            for port in spec.outputs:
                self.assertIn(port.type, dn.WIRED_TYPES, (name, port.name))
            for port in spec.inputs:
                if port.type in ("number", "option"):
                    self.assertEqual(dn.check_value(port, port.default), port.default)

    def test_build_the_example(self):
        d = _block()
        self.assertEqual(d.problems(), [])
        order = d.order()
        for a, b in (("plane_xy1", "sketch1"), ("sketch1", "rectangle1"), ("rectangle1", "circle1"),
                     ("circle1", "extrude1"), ("extrude1", "part1"), ("number1", "rectangle1")):
            self.assertLess(order.index(a), order.index(b), (a, b))
        self.assertEqual(d.values["rectangle1"], {"width": 40.0, "height": 20.0, "x": 0.0, "y": 0.0,
                                                  "fillet": 0.0, "chamfer": 0.0})
        self.assertEqual(d.values["extrude1"]["operation"], "join")

    def test_wires_are_checked(self):
        d = _block()
        with self.assertRaisesRegex(dn.NodeError, "can't go into"):
            d.connect("number1.out", "extrude1.sketch")              # a number into a sketch
        with self.assertRaisesRegex(dn.NodeError, "output to an input"):
            d.connect("rectangle1.width", "circle1.diameter")
        with self.assertRaisesRegex(dn.NodeError, "loop"):
            d.connect("circle1.result", "rectangle1.sketch")         # back up the chain
        with self.assertRaisesRegex(dn.NodeError, "loop"):
            d.connect("extrude1.body", "extrude1.target")            # into itself
        with self.assertRaisesRegex(dn.NodeError, "not wired"):
            d.connect("number1.out", "extrude1.operation")
        with self.assertRaisesRegex(dn.NodeError, "No pin"):
            d.connect("ghost.out", "rectangle1.height")
        # Either order; a new wire into an input replaces the old one.
        d.add_node("number", "height")
        self.assertEqual(d.connect("rectangle1.height", "height.out"), ("height.out", "rectangle1.height"))
        d.connect("number1.out", "rectangle1.height")
        self.assertEqual(d.links["rectangle1.height"], "number1.out")
        with self.assertRaises(dn.NodeError):
            d.add_node("number", "height")                           # taken id
        with self.assertRaises(dn.NodeError):
            d.add_node("number", "Bad Id")

    def test_values_are_checked(self):
        d = _block()
        d.set_value("rectangle1.height", "12,5")                      # a comma is a decimal point too
        self.assertEqual(d.values["rectangle1"]["height"], 12.5)
        for pin, bad in (("rectangle1.height", 0), ("rectangle1.height", "abc"),
                         ("rectangle1.height", float("nan")), ("rectangle1.x", 1e9),
                         ("extrude1.distance", 6000), ("extrude1.operation", "explode"),
                         ("rectangle1.height", True), ("extrude1.target", 3), ("extrude1.sketch", 1)):
            with self.assertRaises(dn.NodeError, msg=(pin, bad)):
                d.set_value(pin, bad)
        with self.assertRaises(dn.NodeError):
            d.set_value("number1.out", 3)                               # an output
        d.set_value("extrude1.operation", "cut")
        self.assertEqual(d.values["extrude1"]["operation"], "cut")

    def test_problems_name_unwired_inputs(self):
        d = dn.DesignNodes()
        d.add_node("extrude")
        self.assertEqual([p[2] for p in d.problems()], ["extrude1.sketch"])     # the target is optional
        d.add_node("sketch")
        self.assertIn("sketch1.plane", [p[2] for p in d.problems()])

    def test_remove_and_disconnect(self):
        d = _block()
        d.disconnect("rectangle1.sketch")
        self.assertNotIn("rectangle1.sketch", d.links)
        d.disconnect("number1.out")                                   # every wire out of it
        self.assertNotIn("rectangle1.width", d.links)
        d.remove_node("circle1")
        pins = list(d.links) + list(d.links.values())
        self.assertFalse([pin for pin in pins if pin.startswith("circle1.")])
        self.assertNotIn("circle1", d.values)
        with self.assertRaises(dn.NodeError):
            d.remove_node("circle1")

    def test_round_trip_and_bad_files(self):
        d = _block()
        d.set_value("extrude1.distance", 25)
        again = dn.DesignNodes.from_dict(d.to_dict())
        self.assertEqual(again.to_dict(), d.to_dict())
        good = d.to_dict()
        bad_cases = [
            [],
            {"nodes": "x"},
            {"nodes": [{"id": "../x", "type": "number"}]},
            {"nodes": [{"id": "a", "type": "nuke"}]},
            {"nodes": [{"id": "a", "type": "number"}, {"id": "a", "type": "number"}]},
            {"nodes": [{"id": "a", "type": "number", "values": {"value": "1e99"}}]},
            {"nodes": [{"id": "a", "type": "number", "values": {"evil": 1}}]},
            {"nodes": [{"id": "a", "type": "number", "values": []}]},
            dict(good, links=good["links"] + [{"from": "extrude1.body", "to": "extrude1.target"}]),
            dict(good, links=good["links"] + [{"from": "plane_xy1.plane", "to": "sketch1.plane"}]),
            dict(good, links=[{"from": "sketch1.plane", "to": "plane_xy1.plane"}]),
            dict(good, links=[{"from": 1, "to": "sketch1.plane"}]),
            {"nodes": [{"id": f"n{i}", "type": "number"} for i in range(dn.MAX_NODES + 1)]},
        ]
        for data in bad_cases:
            with self.assertRaises(dn.NodeError, msg=str(data)[:80]):
                dn.DesignNodes.from_dict(data)

    def test_graph_for_the_canvas(self):
        g = _block().graph()
        self.assertEqual(set(g.nodes), {"plane_xy1", "sketch1", "rectangle1", "circle1", "extrude1", "part1",
                                        "number1"})
        rect = g.nodes["rectangle1"]
        self.assertEqual(rect.comp, "rectangle")
        self.assertEqual([(p.short, p.dir, p.type) for p in rect.pins.values()],
                         [("sketch", "in", "sketch"), ("width", "in", "number"), ("height", "in", "number"),
                          ("x", "in", "number"), ("y", "in", "number"), ("fillet", "in", "number"),
                          ("chamfer", "in", "number"), ("selection", "in", "corners"), ("points", "in", "points"),
                          ("result", "out", "sketch")])
        self.assertEqual(g.pins["rectangle1.height"].value, "20")
        self.assertEqual(g.signals["number1.out"].pins, ["number1.out", "rectangle1.width"])
        self.assertEqual(g.pins["rectangle1.width"].signal, "number1.out")
        self.assertIn(("rectangle1.result", "rectangle1.result", "circle1.sketch"), g.wires())
        self.assertEqual(g.problems, [])
        # Laid out by flow on the generic canvas code: writers left of readers.
        from cnc_ui import node_graph

        pos = node_graph.auto_layout(g, {n: (200.0, 120.0) for n in g.nodes})
        self.assertLess(pos["sketch1"][0], pos["rectangle1"][0])
        self.assertLess(pos["circle1"][0], pos["extrude1"][0])



def _kernel_python():
    """A CAD kernel venv to build with (as test_cad_kernel_plugin)."""
    client = _module("client")
    for venv in (client.VENV, ROOT / "plugins" / ".cad_kernel.data" / "venv", ROOT / ".venv-cad"):
        python = client.venv_python(venv)
        if python.is_file():
            return python
    return None


class CompileTest(unittest.TestCase):
    """The graph as the CAD kernel's 3D features (model3d)."""

    def _hole_block(self):
        d = _block()
        d.set_value("number1.value", 40)
        d.set_value("circle1.diameter", 10)
        return d

    def test_the_chain_makes_one_extrude(self):
        features = dn.compile_model3d(self._hole_block())
        # The extrude, then the Part's body (named after the Part node).
        self.assertEqual([f["type"] for f in features], ["extrude", "combine"])
        self.assertTrue(features[1]["part"])
        f = features[0]
        self.assertEqual((f["type"], f["mode"], f["distance"]), ("extrude", "new", 10.0))
        self.assertEqual(f["plane"]["normal"], [0.0, 0.0, 1.0])
        # The rectangle (from the Number: 40 wide) and the circle, as loops.
        self.assertEqual(len(f["loops"]), 2)
        self.assertEqual(f.get("name"), "extrude1")
        # Checked as the 3D tools' features are (design.check_model3d).
        from cnc_ui.nccam import design

        self.assertEqual(design.check_model3d(features), features)

    def test_numbers_flow_through_math(self):
        d = self._hole_block()
        d.add_node("multiply")
        d.set_value("multiply1.b", 2)
        d.connect("number1.out", "multiply1.a")
        d.connect("multiply1.result", "extrude1.distance")          # 40 x 2 = 80
        f = dn.compile_model3d(d)[0]
        self.assertEqual(f["distance"], 80.0)
        d.set_value("number1.value", 30)                              # the part follows
        self.assertEqual(dn.compile_model3d(d)[0]["distance"], 60.0)

    def test_offset_plane_and_cut(self):
        d = self._hole_block()
        for kind in ("offset_plane", "sketch", "circle", "extrude"):
            d.add_node(kind)
        d.set_value("offset_plane1.distance", 10)
        for a, b in (("plane_xy1.plane", "offset_plane1.plane"), ("offset_plane1.result", "sketch2.plane"),
                     ("sketch2.sketch", "circle2.sketch"), ("circle2.result", "extrude2.sketch"),
                     ("extrude1.body", "extrude2.target")):
            d.connect(a, b)
        d.set_value("extrude2.operation", "cut")
        d.set_value("extrude2.distance", 3)
        first, second, _part = dn.compile_model3d(d)
        self.assertEqual(first["mode"], "new")
        self.assertEqual((second["mode"], second["plane"]["origin"]), ("cut", [0.0, 0.0, 10.0]))

    def test_errors_name_the_node(self):
        d = self._hole_block()
        d.disconnect("sketch1.plane")
        with self.assertRaisesRegex(dn.NodeError, "^sketch1: wire a plane"):
            dn.compile_model3d(d)
        d = self._hole_block()
        d.set_value("number1.value", -5)                              # a width can't be < 0
        with self.assertRaisesRegex(dn.NodeError, "^rectangle1: width must be"):
            dn.compile_model3d(d)
        d = self._hole_block()
        d.add_node("divide")
        d.set_value("divide1.b", 0)
        d.connect("divide1.result", "extrude1.distance")
        with self.assertRaisesRegex(dn.NodeError, "^divide1: b is 0"):
            dn.compile_model3d(d)
        d = dn.DesignNodes()                                          # a sketch with nothing to extrude
        for kind in ("plane_xy", "sketch", "extrude"):
            d.add_node(kind)
        d.connect("plane_xy1.plane", "sketch1.plane")
        d.connect("sketch1.sketch", "extrude1.sketch")
        with self.assertRaisesRegex(dn.NodeError, "^extrude1: The sketch has no closed profile"):
            dn.compile_model3d(d)

    @unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
    def test_real_kernel_volume(self):
        import math

        from cnc_ui.nccam import design

        client = _module("client")
        part = design.Design()                       # starts empty, as new designs do
        part.model3d = dn.compile_model3d(self._hole_block())
        kernel = client.CadKernel(python=_kernel_python())
        try:
            reply = kernel.build(design.to_dict(part))
        finally:
            kernel.close()
        # 40 x 20 x 10 block, a 10 mm hole through it.
        self.assertAlmostEqual(reply["volume_mm3"], 40 * 20 * 10 - math.pi * 5 ** 2 * 10, delta=0.5)



def _plate(pocket=False):
    """Plane XY -> Sketch -> Rectangle 40 x 20 -> Extrude 10 -> Fillet ->
    Part; with `pocket`, a 20 x 10 pocket 4 deep cut from the top before
    the Fillet."""
    d = dn.DesignNodes()
    for kind in ("plane_xy", "sketch", "rectangle", "extrude", "fillet", "part"):
        d.add_node(kind)
    d.connect("plane_xy1.plane", "sketch1.plane")
    d.connect("sketch1.sketch", "rectangle1.sketch")
    d.connect("rectangle1.result", "extrude1.sketch")
    d.connect("extrude1.body", "fillet1.body")
    d.connect("fillet1.result", "part1.body")
    if pocket:
        for kind in ("offset_plane", "sketch", "rectangle", "extrude"):
            d.add_node(kind)
        d.connect("plane_xy1.plane", "offset_plane1.plane")
        d.connect("offset_plane1.result", "sketch2.plane")
        d.connect("sketch2.sketch", "rectangle2.sketch")
        d.set_value("rectangle2.width", 20)
        d.set_value("rectangle2.height", 10)
        d.connect("rectangle2.result", "extrude2.sketch")
        d.connect("extrude1.body", "extrude2.target")
        d.set_value("extrude2.operation", "cut")
        d.set_value("extrude2.distance", 4)
        d.connect("extrude2.body", "fillet1.body")
    return d


class FilletNodesTest(unittest.TestCase):
    """Fillet / Chamfer nodes: a sketch's corners and a body's edges, by
    rule or by number (the view's Numbers)."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_numbers_text(self):
        self.assertEqual(dn.parse_numbers(" 5, 1 ,3-4; 3"), [1, 3, 4, 5])
        self.assertEqual(dn.parse_numbers(""), [])
        self.assertEqual(dn.format_numbers([1, 2, 3, 5, 7, 8]), "1-3, 5, 7-8")
        for bad in ("x", "0", "4-2", "1-200", "-1", "1.5", 3, "9" * 500):
            with self.assertRaises(dn.NodeError, msg=bad):
                dn.parse_numbers(bad)
        d = _plate()
        d.set_value("fillet1.numbers", "3, 1-2")
        self.assertEqual(d.values["fillet1"]["numbers"], "1-3")          # tidied
        with self.assertRaises(dn.NodeError):
            d.set_value("fillet1.numbers", "one")
        with self.assertRaises(dn.NodeError):
            d.set_value("fillet1.edges", "corners")
        saved = d.to_dict()
        saved["nodes"][-2]["values"]["numbers"] = "1; rm -rf"
        with self.assertRaises(dn.NodeError):
            dn.DesignNodes.from_dict(saved)

    def _sketch_corners(self, kind="sketch_fillet"):
        d = dn.DesignNodes()
        for node in ("plane_xy", "sketch", "rectangle", "rectangle", kind):
            d.add_node(node)
        d.connect("plane_xy1.plane", "sketch1.plane")
        d.connect("sketch1.sketch", "rectangle1.sketch")
        d.set_value("rectangle2.x", 60)
        d.connect("rectangle1.result", "rectangle2.sketch")
        d.connect("rectangle2.result", f"{kind}1.sketch")
        return d

    def _kinds(self, d, node):
        return [e["kind"] for e in dn.sketch_of(d, node)["entities"]]

    def test_sketch_fillet_rules(self):
        d = self._sketch_corners()
        self.assertEqual(self._kinds(d, "sketch_fillet1").count("arc"), 8)          # all: both rectangles
        d.set_value("sketch_fillet1.corners", "last")
        kinds = self._kinds(d, "sketch_fillet1")
        self.assertEqual(kinds.count("arc"), 4)
        self.assertIn("rect", kinds)                                                # the first one kept
        d.set_value("sketch_fillet1.corners", "numbers")
        with self.assertRaisesRegex(dn.NodeError, "corner numbers"):
            dn.compile_model3d(d)
        d.set_value("sketch_fillet1.numbers", "1, 5")
        self.assertEqual(self._kinds(d, "sketch_fillet1").count("arc"), 2)
        d.set_value("sketch_fillet1.numbers", "9")
        with self.assertRaisesRegex(dn.NodeError, "corner 9: the sketch has 8 corners"):
            dn.compile_model3d(d)

    def test_sketch_chamfer_and_the_last_shape(self):
        d = self._sketch_corners("sketch_chamfer")
        d.set_value("sketch_chamfer1.corners", "last")
        kinds = self._kinds(d, "sketch_chamfer1")
        self.assertEqual(kinds.count("arc"), 0)
        self.assertEqual(kinds.count("line"), 8)                    # 4 sides + 4 bevels
        d.add_node("circle")                                         # a circle last: no corners
        d.connect("rectangle2.result", "circle1.sketch")
        d.connect("circle1.result", "sketch_chamfer1.sketch")
        with self.assertRaisesRegex(dn.NodeError, "no corners"):
            dn.compile_model3d(d)

    def test_fillet_feature_and_its_extrude(self):
        d = _plate()
        features = dn.compile_model3d(d)
        self.assertEqual([f["type"] for f in features], ["extrude", "fillet", "combine"])
        fillet = features[1]
        self.assertEqual(fillet["rule"], {"body": "extrude1", "edges": "side", "of": "extrude1"})
        self.assertEqual((fillet["size"], fillet["node"]), (2.0, "fillet1"))
        # Through a Chamfer: still that extrude's edges.
        d.add_node("chamfer")
        d.connect("extrude1.body", "chamfer1.body")
        d.connect("chamfer1.result", "fillet1.body")
        d.set_value("chamfer1.edges", "end")
        features = dn.compile_model3d(d)
        self.assertEqual([f["type"] for f in features], ["extrude", "chamfer", "fillet", "combine"])
        self.assertEqual(features[2]["rule"]["of"], "extrude1")
        self.assertEqual(features[1]["size"], 1.0)
        d.set_value("fillet1.edges", "numbers")
        d.set_value("fillet1.numbers", "2-3")
        self.assertEqual(dn.compile_model3d(d)[2]["rule"], {"body": "extrude1", "edges": "numbers",
                                                              "numbers": [2, 3]})
        d.set_eye("fillet1", False)
        self.assertTrue(dn.compile_model3d(d)[2]["hidden"])

    def test_selection_nodes(self):
        d = _plate()
        for kind in ("edge_selection", "chamfer"):
            d.add_node(kind)
        d.set_value("edge_selection1.edges", "numbers")
        d.set_value("edge_selection1.numbers", "4, 1-2")
        # One selection into two nodes; it wins over their own edges.
        d.connect("extrude1.body", "chamfer1.body")
        d.connect("chamfer1.result", "fillet1.body")
        d.connect("edge_selection1.selection", "fillet1.selection")
        d.connect("edge_selection1.selection", "chamfer1.selection")
        features = dn.compile_model3d(d)
        for feature in features[1:-1]:
            self.assertEqual(feature["rule"], {"body": "extrude1", "edges": "numbers", "numbers": [1, 2, 4]})
        d.set_value("edge_selection1.edges", "end")
        self.assertEqual(dn.compile_model3d(d)[2]["rule"]["of"], "extrude1")
        d.set_value("edge_selection1.edges", "numbers")
        d.set_value("edge_selection1.numbers", "")
        with self.assertRaisesRegex(dn.NodeError, "^edge_selection1: type the numbers"):
            dn.compile_model3d(d)
        # Corners and edges don't mix.
        d.add_node("corner_selection")
        with self.assertRaisesRegex(dn.NodeError, "A corners can't go into a edges input"):
            d.connect("corner_selection1.selection", "fillet1.selection")
        self.assertEqual(dn.options_of("fillet", "edges"), ("side", "start", "end", "feature", "all", "numbers"))
        self.assertEqual(dn.options_of("fillet", "radius"), ())
        self.assertEqual(dn.options_of("nope", "edges"), ())
        # Saved and read back with its wires.
        again = dn.DesignNodes.from_dict(d.to_dict())
        self.assertEqual(again.links["fillet1.selection"], "edge_selection1.selection")

    def test_corner_selection_into_a_sketch_fillet(self):
        d = self._sketch_corners()
        d.add_node("corner_selection")
        d.set_value("corner_selection1.corners", "last")
        d.connect("corner_selection1.selection", "sketch_fillet1.selection")
        self.assertEqual(self._kinds(d, "sketch_fillet1").count("arc"), 4)        # not all 8

    def test_worker_checks_the_rule(self):
        worker = _module("worker")
        features = dn.compile_model3d(_plate())
        ops = worker.check_model3d(features)
        self.assertIs(ops[1]["rule"]["source"], ops[0])                 # the extrude op itself
        self.assertEqual(ops[0]["node"], "extrude1")
        bad = [dict(features[1], rule=dict(features[1]["rule"], of="extrude9"))]
        with self.assertRaisesRegex(worker.InputError, "isn't before it"):
            worker.check_model3d([features[0]] + bad)
        with self.assertRaisesRegex(worker.InputError, "isn't before it"):
            worker.check_model3d(bad)                                   # the fillet first
        for rule in ({"edges": "sides", "body": "b"}, {"edges": "all"}, "all",
                     {"edges": "numbers", "body": "b", "numbers": [0]},
                     {"edges": "numbers", "body": "b", "numbers": [True]},
                     {"edges": "numbers", "body": "b", "numbers": list(range(1, 300))}):
            with self.assertRaises(worker.InputError, msg=rule):
                worker.check_model3d([features[0], dict(features[1], rule=rule)])

    def test_shapes_keep_a_fillet_to_their_edges(self):
        # A sketch wired into shapes goes with the rule, its construction
        # shapes left out; the worker checks it and measures edges with it.
        worker = _module("worker")
        d = _plate()
        d.connect("rectangle1.result", "fillet1.shapes")
        d.set_value("fillet1.edges", "end")
        rule = dn.compile_model3d(d)[1]["rule"]
        self.assertEqual([e["kind"] for e in rule["shapes"]["entities"]], ["rect"])
        ops = worker.check_model3d(dn.compile_model3d(d))
        shapes = ops[1]["rule"]["shapes"]
        self.assertEqual(shapes["entities"], [{"kind": "rect", "p1": [-20.0, -10.0], "p2": [20.0, 10.0]}])
        self.assertEqual(shapes["y"], [0.0, 1.0, 0.0])
        self.assertAlmostEqual(worker._shape_distance((20.0, 3.0), shapes["entities"][0]), 0.0)
        self.assertAlmostEqual(worker._shape_distance((0.0, 0.0), shapes["entities"][0]), 10.0)
        self.assertAlmostEqual(worker._shape_distance((5.0, 0.0), {"kind": "circle", "c": [0, 0], "r": 4}), 1.0)
        self.assertAlmostEqual(worker._shape_distance((3.0, 4.0), {"kind": "line", "p1": [0, 0], "p2": [10, 0]}),
                               4.0)
        # Only construction shapes (a Construction's guide): nothing to keep to.
        d2 = _plate()
        d2.add_node("construction")
        d2.connect("rectangle1.result", "construction1.sketch")
        d2.connect("construction1.result", "fillet1.shapes")
        with self.assertRaisesRegex(dn.NodeError, "no lines"):
            dn.compile_model3d(d2)
        # Edge numbers ignore it.
        d.set_value("fillet1.edges", "numbers")
        d.set_value("fillet1.numbers", "1")
        self.assertNotIn("shapes", dn.compile_model3d(d)[1]["rule"])
        # Bad shapes from a file are refused.
        features = dn.compile_model3d(_plate())
        for shapes in ("x", {"plane": {}, "entities": []},
                       {"plane": rule["shapes"]["plane"], "entities": []},
                       {"plane": rule["shapes"]["plane"], "entities": [{"kind": "circle", "c": [0, 0], "r": -1}]},
                       {"plane": rule["shapes"]["plane"], "entities": [{"kind": "spline"}]},
                       {"plane": rule["shapes"]["plane"],
                        "entities": [{"kind": "line", "p1": [0, float("nan")], "p2": [1, 1]}]}):
            bad = dict(features[1], rule=dict(features[1]["rule"], edges="end", shapes=shapes))
            with self.assertRaises(worker.InputError, msg=shapes):
                worker.check_model3d([features[0], bad])

    def test_numbers_for_the_selected_node(self):
        node_view = _module("node_view")
        d = _plate()
        mids = [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)]
        edges, corners = node_view.node_numbers(d, "fillet1", {"fillet1": mids})
        self.assertEqual(edges, [(mids[0], "1"), (mids[1], "2")])
        self.assertEqual(corners, [])
        edges, corners = node_view.node_numbers(d, "rectangle1", {"fillet1": mids})
        self.assertIsNone(edges)                                         # the part's own
        self.assertEqual([text for _p, text in corners], ["1", "2", "3", "4"])
        self.assertEqual(corners[0][0][2], 0.03)                         # just over the plane
        d2 = self._sketch_corners()
        _edges, corners = node_view.node_numbers(d2, "sketch_fillet1", {})
        self.assertEqual(len(corners), 8)                                # its input's, not its result's
        self.assertEqual(node_view.node_numbers(d2, "", {}), (None, []))

    def test_view_numbers(self):
        view = _module("view").CadView()
        self.assertFalse(view.numbers_visible())
        view.set_bodies(None, None)
        view._edge_lines = [np.array([[0.0, 0, 0], [10, 0, 0]]), np.array([[0.0, 0, 0], [0, 4, 0], [0, 8, 0]])]
        view.set_numbers_visible(True)
        self.assertTrue(view._numbers_button.isChecked())
        texts = [(a.GetInput(), a.GetPosition()) for a in view._number_actors]
        self.assertEqual(texts, [("1", (5.0, 0.0, 0.0)), ("2", (0.0, 4.0, 0.0))])
        view.set_node_numbers([((1.0, 1.0, 1.0), "7")], [((2.0, 2.0, 0.0), "1")])
        self.assertEqual([a.GetInput() for a in view._number_actors], ["7", "1"])
        view._numbers_button.click()                                     # off
        self.assertEqual(view._number_actors, [])

    def test_plugin_keeps_checked_node_edges(self):
        plugin = _module("plugin")
        reply = {"mesh": {"node_edges": {"fillet1": [[1, 2, 3]], "bad": [[1, "x", 3]], 5: [[0, 0, 0]],
                                         "nan": [[float("nan"), 0, 0]]}}}
        self.assertEqual(plugin._node_edges(reply), {"fillet1": [(1.0, 2.0, 3.0)]})
        self.assertEqual(plugin._node_edges({"mesh": "x"}), {})
        self.assertEqual(plugin._node_edges({}), {})

    @unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
    def test_real_kernel_rules(self):
        import math

        from cnc_ui.nccam import design

        client = _module("client")
        kernel = client.CadKernel(python=_kernel_python())

        def build(d):
            part = design.Design()
            part.model3d = dn.compile_model3d(d)
            return kernel.build(design.to_dict(part))

        try:
            d = _plate()
            d.set_value("extrude1.distance", 10)
            reply = build(d)
            # R2 on the four vertical corners of a 40 x 20 x 10 block.
            self.assertAlmostEqual(reply["volume_mm3"], 8000 - 4 * (4 - math.pi) * 10, delta=0.01)
            self.assertEqual(len(reply["mesh"]["node_edges"]["fillet1"]), 12)     # its input's edges
            d.set_value("fillet1.edges", "numbers")
            d.set_value("fillet1.numbers", "1")
            self.assertLess(build(d)["volume_mm3"], 8000)
            d.set_value("fillet1.numbers", "13")
            with self.assertRaisesRegex(Exception, "edge 13: the body has 12 edges"):
                build(d)
            # A pocket: its corners (inside) gain, its rim loses.
            d = _plate(pocket=True)
            d.set_value("extrude1.distance", 10)
            self.assertGreater(build(d)["volume_mm3"], 7200)
            d.set_value("fillet1.edges", "start")
            self.assertLess(build(d)["volume_mm3"], 7200)
        finally:
            kernel.close()


class ConstructionNodesTest(unittest.TestCase):
    """The Construction node: a sketch's shapes as guides (copied, offset
    or converted) and their points, where a Rectangle / Circle clones."""

    def _chain(self, **values):
        # Plate 120 x 80 -> Construction -> Circle at its points -> Extrude.
        d = dn.DesignNodes()
        for node in ("plane_xy", "sketch", "rectangle", "construction", "circle", "extrude", "part"):
            d.add_node(node)
        for a, b in (("plane_xy1.plane", "sketch1.plane"), ("sketch1.sketch", "rectangle1.sketch"),
                     ("rectangle1.result", "construction1.sketch"), ("construction1.result", "circle1.sketch"),
                     ("construction1.points", "circle1.points"), ("circle1.result", "extrude1.sketch"),
                     ("extrude1.body", "part1.body")):
            d.connect(a, b)
        d.set_value("rectangle1.width", 120)
        d.set_value("rectangle1.height", 80)
        d.set_value("circle1.diameter", 6)
        for pin, value in dict({"shapes": "all", "keep": "copy"}, **values).items():
            d.set_value(f"construction1.{pin}", value)
        return d

    def test_wiring_a_shape_in_makes_it_a_guide(self):
        # Plate -> hole pattern rectangle -> Construction (its defaults:
        # the last shape, converted) -> Circle at the corners.
        d = dn.DesignNodes()
        for node in ("plane_xy", "sketch", "rectangle", "rectangle", "construction", "circle"):
            d.add_node(node)
        for a, b in (("plane_xy1.plane", "sketch1.plane"), ("sketch1.sketch", "rectangle1.sketch"),
                     ("rectangle1.result", "rectangle2.sketch"), ("rectangle2.result", "construction1.sketch"),
                     ("construction1.result", "circle1.sketch"), ("construction1.points", "circle1.points")):
            d.connect(a, b)
        d.set_value("rectangle1.width", 120)
        d.set_value("rectangle1.height", 80)
        d.set_value("rectangle2.width", 100)
        d.set_value("rectangle2.height", 60)
        entities = dn.sketch_of(d, "circle1")["entities"]
        self.assertEqual([(e["kind"], bool(e.get("construction"))) for e in entities],
                         [("rect", False), ("rect", True)] + [("circle", False)] * 4)
        self.assertEqual(entities[1]["p1"], [-50.0, -30.0])

    def _split(self, d, node="circle1"):
        entities = dn.sketch_of(d, node)["entities"]
        return ([e for e in entities if not e.get("construction")], [e for e in entities if e.get("construction")])

    def test_copy_with_an_inset_puts_a_hole_in_each_corner(self):
        d = self._chain(offset=-10)
        shapes, guides = self._split(d)
        self.assertEqual([(e["kind"], e["p1"], e["p2"]) for e in guides], [("rect", [-50, -30], [50, 30])])
        holes = sorted(tuple(e["c"]) for e in shapes if e["kind"] == "circle")
        self.assertEqual(holes, [(-50, -30), (-50, 30), (50, -30), (50, 30)])
        self.assertIn("rect", [e["kind"] for e in shapes])               # the plate stays a shape
        feature = dn.compile_model3d(d)[-2]
        self.assertEqual((len(feature["loops"]), feature["holes"]), (5, [1, 2, 3, 4]))   # the guide: no profile
        d.set_value("rectangle1.width", 100)                             # the holes follow the plate
        self.assertIn((40, -30), [tuple(e["c"]) for e in self._split(d)[0] if e["kind"] == "circle"])

    def test_keep_shapes_and_points(self):
        d = self._chain()                                                # copy, no offset: on the plate's corners
        shapes, guides = self._split(d)
        self.assertEqual(len(guides), 1)
        self.assertEqual(len([e for e in shapes if e["kind"] == "circle"]), 4)
        d.set_value("construction1.keep", "convert")                     # the plate itself becomes the guide
        shapes, guides = self._split(d)
        self.assertEqual([e["kind"] for e in shapes], ["circle"] * 4)
        self.assertEqual(len(guides), 1)
        d.set_value("construction1.at", "centres")
        self.assertEqual([e["c"] for e in self._split(d)[0]], [[0.0, 0.0]])
        d.set_value("construction1.at", "all")
        self.assertEqual(len(self._split(d)[0]), 5)

    def test_last_shape_and_circle_centres(self):
        d = self._chain(shapes="last", at="centres", keep="convert")
        d.add_node("circle")                                             # three bosses, guides for holes
        d.connect("rectangle1.result", "circle2.sketch")
        d.connect("circle2.result", "construction1.sketch")
        d.set_value("circle2.diameter", 30)
        d.set_value("circle2.x", 20)
        shapes, guides = self._split(d)
        self.assertEqual([(e["kind"], e["c"]) for e in guides], [("circle", [20, 0])])   # only the last shape
        self.assertEqual([e["c"] for e in shapes if e["kind"] == "circle"], [[20.0, 0.0]])
        d.set_value("circle1.x", 5)                                      # x, y move every copy
        self.assertEqual([e["c"] for e in self._split(d)[0] if e["kind"] == "circle"], [[25.0, 0.0]])

    def test_rectangle_clones_and_limits(self):
        d = self._chain(offset=-10)
        d.add_node("rectangle")
        d.connect("construction1.points", "rectangle2.points")
        d.connect("construction1.result", "rectangle2.sketch")
        d.set_value("rectangle2.width", 4)
        d.set_value("rectangle2.height", 4)
        self.assertEqual(len([e for e in dn.sketch_of(d, "rectangle2")["entities"] if e["kind"] == "rect"]), 6)
        d = self._chain(at="centres")
        d.disconnect("construction1.sketch")
        d.connect("sketch1.sketch", "construction1.sketch")              # nothing to make construction
        with self.assertRaisesRegex(dn.NodeError, "no shapes"):
            dn.compile_model3d(d)
        for bad in ([], [[1]], [[1, float("nan")]], [[0, 0]] * (dn.MAX_POINTS + 1), "1,2"):
            with self.assertRaises(dn.NodeError, msg=repr(bad)):
                dn._check_points(bad)
        with self.assertRaises(dn.NodeError):
            self._chain(offset=-70)                                      # set_value checks only the range...
            dn.compile_model3d(self._chain(offset=-70))                  # ...the build refuses the inset

    @unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
    def test_real_kernel_corner_holes(self):
        import math

        from cnc_ui.nccam import design

        client = _module("client")
        part = design.Design()
        part.model3d = dn.compile_model3d(self._chain(offset=-10))   # 120 x 80 x 10, four 6 mm holes
        kernel = client.CadKernel(python=_kernel_python())
        try:
            reply = kernel.build(design.to_dict(part))
        finally:
            kernel.close()
        # The guide is no hole: only the four copies are cut.
        self.assertAlmostEqual(reply["volume_mm3"], 120 * 80 * 10 - 4 * math.pi * 9 * 10, delta=5)

    def test_guides_are_drawn_dotted_with_their_points(self):
        nv = _module("node_view")
        d = self._chain(offset=-10)
        lines, fills, guides, dots = nv.sketch_drawing(dn.sketch_of(d, "circle1"))
        self.assertEqual(len(lines), 5)                          # the plate and 4 holes, solid
        self.assertGreater(len(guides), 40)                      # the 100 x 60 guide in short pieces
        self.assertTrue(all(len(piece) >= 2 for piece in guides))   # a mark round a corner has 3
        self.assertEqual(sorted((round(p[0]), round(p[1])) for p in dots),
                         [(-50, -30), (-50, 30), (0, 0), (50, -30), (50, 30)])   # corners and centre
        self.assertEqual(nv.sketch_drawing(dn.sketch_of(self._chain(), "rectangle1"))[2:], ([], []))

    def test_saved_graph_round_trips(self):
        d = self._chain(offset=-10, at="all")
        again = dn.DesignNodes.from_dict(d.to_dict())
        self.assertEqual(again.links, d.links)
        self.assertEqual(dn.compile_model3d(again), dn.compile_model3d(d))


class NodesViewTest(unittest.TestCase):
    """The Nodes view (node_view.py): the canvas's requests as graph edits,
    the part saved as the graph entry and its compiled features."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.nv = _module("node_view")

    def setUp(self):
        from cnc_ui.design_feed import DesignFeed
        from cnc_ui.nccam import design
        from cnc_ui.plugins import DesignApi

        self.feed = DesignFeed()
        self.feed.publish(design.to_dict(design.Design()))
        self.saved = []
        # The Design page's part: a plugin's model3d applied as the new design.
        self.feed.model3dRequested.connect(self._apply)
        self.plugin = types.SimpleNamespace(context=types.SimpleNamespace(design=DesignApi(self.feed, ["design"])))

    def _apply(self, model3d):
        self.saved.append(model3d)
        self.feed.publish(dict(self.feed.latest(), model3d=model3d))

    def _editor(self):
        editor = self.nv.NodesEditor(self.plugin)
        editor.resize(900, 600)
        return editor

    def test_map_and_details_hidden_at_start(self):
        """Under the 3D view the graph is short: no map or details box
        until View ▾ asks for them; Pan and Full screen at hand."""
        editor = self._editor()
        self.assertFalse(editor.canvas.map_shown())
        self.assertFalse(editor.canvas.details_shown())
        self.assertFalse(editor.canvas.pan_mode())
        asked = []
        editor.fullscreenToggled.connect(asked.append)
        editor.fullscreen_button.click()
        self.assertTrue(editor.is_fullscreen())
        editor.set_fullscreen(False)
        self.assertEqual(asked, [True, False])

    def _build_chain(self, editor):
        c = editor.canvas
        for i, kind in enumerate(("plane_xy", "sketch", "rectangle", "extrude", "part")):
            c.addComponentRequested.emit(kind, 250.0 * i, 0.0)
        for a, b in (("plane_xy1.plane", "sketch1.plane"), ("sketch1.sketch", "rectangle1.sketch"),
                     ("rectangle1.result", "extrude1.sketch"), ("extrude1.body", "part1.body")):
            c.connectRequested.emit(a, b)

    def test_edits_save_the_graph_and_its_features(self):
        editor = self._editor()
        self._build_chain(editor)
        model3d = self.feed.latest()["model3d"]
        self.assertEqual(model3d[0]["type"], "nodes")
        self.assertEqual([f["type"] for f in model3d[1:]], ["extrude", "combine"])
        self.assertEqual(model3d[0]["positions"]["rectangle1"], [500.0, 0.0])
        # A value typed on the canvas: the part follows.
        editor.canvas.valueEdited.emit("extrude1.distance", "25")
        self.assertEqual(self.feed.latest()["model3d"][1]["distance"], 25.0)
        self.assertIn("1 feature", editor._status.text())
        # The graph checks out when read back (as after Open).
        doc, positions = self.nv.load_graph(self.feed.latest()["model3d"])
        self.assertEqual(sorted(doc.types), ["extrude1", "part1", "plane_xy1", "rectangle1", "sketch1"])
        self.assertIn("sketch1", positions)

    def test_choices_picked_from_a_list(self):
        editor = self._editor()
        c = editor.canvas
        c.addComponentRequested.emit("sketch_fillet", 0.0, 0.0)
        pin = c._graph.pins["sketch_fillet1.corners"]
        self.assertEqual(c.pin_choices(pin), ("all", "last", "numbers"))
        self.assertEqual(c.pin_choices(c._graph.pins["sketch_fillet1.radius"]), ())
        # A double tap: the list, the current one checked; a pick sets it.
        c.edit_value("sketch_fillet1.corners")
        menu = c._choices_menu
        acts = [a for a in menu.actions() if a.text() in ("all", "last", "numbers")]
        self.assertEqual([a.isChecked() for a in acts], [True, False, False])
        acts[1].trigger()
        menu.close()
        self.assertEqual(editor._doc.values["sketch_fillet1"]["corners"], "last")
        self.assertIsNone(getattr(c, "_value_editor", None))          # nothing to type
        # Dragged off the pin: the same list.
        c._choices_menu = None
        c._choice_menu("sketch_fillet1.corners", QPointF(10, 10))
        self.assertIsNotNone(c._choices_menu)
        c._choices_menu.close()
        # The numbers are typed, and tidied.
        self.assertEqual(c.check_value("text", " 3, 1-2 "), "1-3")
        with self.assertRaises(ValueError):
            c.check_value("text", "abc")
        c.valueEdited.emit("sketch_fillet1.numbers", "1-3")
        self.assertEqual(editor._doc.values["sketch_fillet1"]["numbers"], "1-3")

    def test_an_unfinished_graph_shows_what_works(self):
        editor = self._editor()
        self._build_chain(editor)
        # A chamfer added, then removed: the part (and the Browser) follow
        # even while another node has a problem.
        editor.canvas.addComponentRequested.emit("chamfer", 0.0, 300.0)
        editor.canvas.connectRequested.emit("extrude1.body", "chamfer1.body")
        editor.canvas.addComponentRequested.emit("extrude", 0.0, 500.0)      # no sketch: a problem
        model3d = self.feed.latest()["model3d"]
        self.assertIn("chamfer", [f["type"] for f in model3d])
        self.assertIn("extrude2: wire a sketch", editor._status.text())
        editor.canvas.actionRequested.emit("remove_node", "chamfer1")
        model3d = self.feed.latest()["model3d"]
        self.assertNotIn("chamfer", [f["type"] for f in model3d])
        self.assertIn("extrude1", [f.get("node") for f in model3d])
        editor.canvas.actionRequested.emit("remove_node", "extrude2")
        # Its sketch unwired: the nodes before it are fine, nothing after
        # it is built (the part follows the graph as it is).
        editor.canvas.actionRequested.emit("disconnect", "sketch1.plane")
        model3d = self.feed.latest()["model3d"]
        self.assertEqual([f["type"] for f in model3d], ["nodes"])
        self.assertNotIn("sketch1.plane", [link["to"] for link in model3d[0]["graph"]["links"]])
        self.assertIn("sketch1: wire a plane", editor._status.text())
        # A refused edit (a number into a sketch) changes nothing.
        editor.canvas.addComponentRequested.emit("number", 0.0, 300.0)
        count = len(self.saved)
        editor.canvas.connectRequested.emit("number1.out", "extrude1.sketch")
        self.assertEqual(len(self.saved), count)
        self.assertIn("go into", editor._status.text())

    def test_selected_node_sketch_in_the_3d_view(self):
        shown = []
        view = types.SimpleNamespace(set_node_sketch=lambda lines, fills, guides=(), dots=():
                                     shown.append((lines, fills)))
        self.plugin.design_view = lambda: view
        editor = self._editor()
        editor.show()
        c = editor.canvas
        for i, kind in enumerate(("plane_xy", "sketch", "rectangle")):
            c.addComponentRequested.emit(kind, 250.0 * i, 0.0)
        c.connectRequested.emit("plane_xy1.plane", "sketch1.plane")
        c.connectRequested.emit("sketch1.sketch", "rectangle1.sketch")
        # No Extrude yet: the rectangle selected shows in 3D, filled.
        self.assertTrue(editor.focus_node("rectangle1"))
        lines, fills = shown[-1]
        self.assertEqual(len(lines), 1)
        self.assertEqual(len(fills), 1)
        self.assertTrue(all(abs(p[2] - 0.03) < 1e-9 for p in lines[0]))   # on XY, just above it
        editor._on_selection("node", "plane_xy1")                            # no sketch there
        self.assertEqual(shown[-1], ([], []))
        self.assertFalse(editor.focus_node("nope"))
        editor._on_selection("node", "sketch1")                              # an empty sketch
        self.assertEqual(shown[-1], ([], []))
        editor.hide()
        self.assertEqual(shown[-1], ([], []))
        # A graph not wired through: what can be worked out is.
        doc = dn.DesignNodes()
        doc.add_node("rectangle")
        self.assertIsNone(dn.sketch_of(doc, "rectangle1"))
        self.assertEqual(self.nv.sketch_drawing(None), ([], [], [], []))

    def test_wire_dropped_adds_a_wired_node(self):
        editor = self._editor()
        editor.canvas.addComponentRequested.emit("sketch", 0.0, 0.0)
        editor.canvas.addWiredRequested.emit("sketch1.sketch", "comp", "circle", 300.0, 0.0)
        self.assertEqual(editor._doc.links, {"circle1.sketch": "sketch1.sketch"})
        editor.canvas.addWiredRequested.emit("sketch1.plane", "comp", "plane_yz", -300.0, 0.0)
        self.assertEqual(editor._doc.links["sketch1.plane"], "plane_yz1.plane")
        self.assertEqual(self.nv.landing_port("extrude", "body", "in"), "target")
        self.assertIsNone(self.nv.landing_port("number", "sketch", "in"))

    def test_undo_reloads_the_graph(self):
        editor = self._editor()
        self._build_chain(editor)
        before = self.saved[-2]
        self.feed.publish(dict(self.feed.latest(), model3d=before))             # as the page's Undo
        self.assertNotIn("extrude1.body", set(editor._doc.links.values()))
        self.assertIn("extrude1", editor._doc.types)

    def test_a_hand_made_part_is_left_alone(self):
        plane = {"type": "plane", "name": "Plane1", "origin": [0, 0, 5], "normal": [0, 0, 1]}
        self.feed.publish(dict(self.feed.latest(), model3d=[plane]))
        editor = self._editor()
        self.assertIn("made with the 3D tools", editor._status.text())
        editor.canvas.addComponentRequested.emit("number", 0.0, 0.0)
        self.assertEqual(self.saved, [])
        self.assertTrue(self.nv.hand_made(self.feed.latest()["model3d"]))
        self.assertFalse(self.nv.hand_made([]))

    def test_canvas_menus_use_the_catalog(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtWidgets import QMenu

        editor = self._editor()
        menu = QMenu()
        editor.canvas._fill_add_menu(menu, QPointF(0, 0))
        texts = [a.text() for a in menu.actions() if a.text()]
        for category in dn.CATEGORIES:
            self.assertIn(f"Add {category}", texts)
        self.assertNotIn("New Monitor", texts)
        # Every entry with an icon (Add categories, groups, note, arrange, fit).
        self.assertEqual([a.text() for a in menu.actions() if a.text() and a.icon().isNull()], [])
        found = [a.text() for a in editor.canvas._search_entries(menu, "rect", 0, 0)]
        # The corner nodes' descriptions name the Rectangle too.
        self.assertEqual(found, ["Rectangle    Sketch", "Construction    Sketch", "Merge Sketches    Sketch",
                                 "Sketch Fillet    Sketch",
                                 "Sketch Chamfer    Sketch", "Corner Selection    Selection"])
        editor.canvas.addComponentRequested.emit("sketch", 0.0, 0.0)
        drop = editor.canvas._wire_drop_menu("sketch1.sketch", QPointF(0, 0), QPointF(50, 50))
        titles = [a.text() for a in drop.actions() if a.text()][1:]
        self.assertEqual(titles, ["Rectangle  ·  sketch", "Circle  ·  sketch", "Construction  ·  sketch",
                                  "Merge Sketches  ·  sketch", "Sketch Fillet  ·  sketch",
                                  "Sketch Chamfer  ·  sketch", "Extrude  ·  sketch", "Fillet  ·  shapes",
                                  "Chamfer  ·  shapes"])
        # Each node with its card's icon, in the menus too.
        self.assertTrue(all(not a.icon().isNull() for a in drop.actions() if a.text() and not a.isSeparator()
                            and a.text() in titles))
        self.assertTrue(all(not a.icon().isNull() for a in editor.canvas._search_entries(menu, "rect", 0, 0)))
        sub = next(a.menu() for a in menu.actions() if a.text() == "Add Sketch")
        self.assertTrue(all(not a.icon().isNull() for a in sub.actions()))
        drop.close()
        self.assertEqual(editor.canvas.type_color("plane").name(), "#e8a37c")
        # Cards with the tree's icons where a node makes the same thing.
        graph = editor.canvas._graph
        self.assertTrue(editor.canvas.node_icon_key(graph.nodes["sketch1"]).endswith("new_sketch.svg"))
        from cnc_ui.widgets.node_canvas import node_icon

        self.assertFalse(node_icon(editor.canvas.node_icon_key(graph.nodes["sketch1"]), "#ffffff").isNull())
        with self.assertRaises(ValueError):
            editor.canvas.check_value("sketch", "1")

    @unittest.skipUnless(_kernel_python(), "no CAD kernel venv installed")
    def test_kernel_builds_a_part_with_its_graph(self):
        from cnc_ui.nccam import design

        editor = self._editor()
        self._build_chain(editor)
        client = _module("client")
        kernel = client.CadKernel(python=_kernel_python())
        try:
            reply = kernel.build(self.feed.latest())                 # the graph entry is skipped
        finally:
            kernel.close()
        self.assertAlmostEqual(reply["volume_mm3"], 40 * 20 * 10, delta=0.5)
        self.assertEqual(design.from_dict(self.feed.latest()).model3d[0]["type"], "nodes")


class NodesThen3DToolsTest(unittest.TestCase):
    """A node-made part, then the 3D tools: a sketch on one of its faces
    and an extrude after the graph's features, kept when the graph
    compiles again; the graph's own features change only with nodes."""

    def setUp(self):
        from tests import test_cad_kernel_plugin as t

        t.SketcherFlowTest.setUpClass()
        self.case = t.SketcherFlowTest("test_no_undo_buttons_in_the_panel")
        self.case.setUp()
        self.nv = _module("node_view")
        plugin = self.case.plugin
        plugin.graph_feature = lambda i: self.nv.from_graph(self.case.feed.latest().get("model3d", []), i)
        self.case.feed.model3dRequested.connect(self._apply)
        self.doc = dn.DesignNodes()
        for kind in ("plane_xy", "sketch", "rectangle", "extrude", "part"):
            self.doc.add_node(kind)
        for a, b in (("plane_xy1.plane", "sketch1.plane"), ("sketch1.sketch", "rectangle1.sketch"),
                     ("rectangle1.result", "extrude1.sketch"), ("extrude1.body", "part1.body")):
            self.doc.connect(a, b)
        model3d, error = self.nv.part_model3d(self.doc, {}, [])
        self.assertEqual(error, "")
        self._apply(model3d)

    def _apply(self, model3d):
        self.case.feed.publish(dict(self.case.feed.latest(), model3d=model3d))

    def test_sketch_and_extrude_on_the_node_part(self):
        c = self.case
        panel = c.ribbon.CadModelPanel(c.plugin)
        for key in ("new_sketch", "extrude", "offset_plane", "fillet", "chamfer"):
            self.assertTrue(panel.model_ribbon.buttons[key].isEnabled(), key)
        panel.model_ribbon.buttons["new_sketch"].click()
        c.view.facePicked.emit(0)                                  # a face of the part
        panel.sketch_ribbon.buttons["circle"].click()
        c.view.planePressed.emit(0, 0)
        c.view.planePressed.emit(5, 0)
        panel.finish_sketch()
        panel.model_ribbon.buttons["extrude"].click()
        self.assertTrue(c.extrude_tool.active)
        c.extrude_tool.apply()
        model3d = c.feed.latest()["model3d"]
        self.assertEqual([f["type"] for f in model3d], ["nodes", "extrude", "combine", "extrude"])
        self.assertEqual(self.nv.graph_span(model3d), (1, 3))
        self.assertFalse(self.nv.from_graph(model3d, 3))
        # The graph compiles again (a node edit): the added extrude stays last.
        self.doc.set_value("extrude1.distance", "30")
        graph, added = self.nv.split_part(model3d)
        again, error = self.nv.part_model3d(self.doc, {}, graph, added)
        self.assertEqual(error, "")
        self.assertEqual(again[1]["distance"], 30.0)
        self.assertEqual(again[2], model3d[2])
        self.assertEqual(again[0]["count"], 2)                         # the extrude, the Part's body
        # The graph's extrude: only with nodes; the added one opens.
        panel.edit_feature(1)
        self.assertFalse(c.extrude_tool.active)
        self.assertIn("made with nodes", panel._message.text())
        panel.edit_feature(3)                   # after the Part's body step
        self.assertTrue(c.extrude_tool.active)

    def test_browser_marks_and_goes_to_the_nodes(self):
        c = self.case
        model3d = c.feed.latest()["model3d"]
        nv = self.nv
        self.assertEqual(nv.node_for_feature(model3d, 1), "extrude1")
        self.assertIsNone(nv.node_for_feature(model3d, 0))           # the graph entry itself
        self.assertEqual(nv.sketch_node_for(self.doc, "extrude1"), "sketch1")
        c.plugin.graph_node = lambda i: nv.node_for_feature(c.feed.latest()["model3d"], i)
        c.plugin.sketch_node = lambda i: nv.sketch_node_for(self.doc, c.plugin.graph_node(i)) \
            if c.plugin.graph_node(i) else None
        c.plugin.bodies = ["extrude1"]
        focused = []
        c.plugin.focus_node = focused.append
        browser = _module("browser").Browser(c.plugin)
        role = _module("browser")._NODE_ROLE
        rows = {}

        def walk(item):
            rows[item.text(0)] = item
            for i in range(item.childCount()):
                walk(item.child(i))
        walk(browser.tree.topLevelItem(0))
        self.assertEqual(rows["extrude1"].data(0, role), "extrude1")        # the feature (and body)
        self.assertEqual(rows["sketch1"].data(0, role), "sketch1")
        browser._on_double_clicked(rows["sketch1"], 0)
        self.assertEqual(focused, ["sketch1"])
        self.assertIsNone(rows["Origin"].data(0, role))

    def test_browser_node_column(self):
        c = self.case
        nv = self.nv
        c.plugin.graph_node = lambda i: nv.node_for_feature(c.feed.latest()["model3d"], i)
        c.plugin.sketch_node = lambda i: "sketch1" if c.plugin.graph_node(i) else None
        focused = []
        c.plugin.focus_node = focused.append
        browser_mod = _module("browser")
        browser = browser_mod.Browser(c.plugin)
        features = [browser.tree.topLevelItem(0).child(i) for i in range(browser.tree.topLevelItem(0).childCount())]
        extrude = next(f for f in features if f.text(0) == "Features").child(0)
        # Its own icon kept; the node icon in the column left of the eye.
        self.assertFalse(extrude.icon(0).isNull())
        self.assertFalse(extrude.icon(browser_mod._NODE_COLUMN).isNull())
        self.assertEqual(browser.tree.header().visualIndex(browser_mod._NODE_COLUMN), 1)
        browser._on_clicked(extrude, browser_mod._NODE_COLUMN)
        self.assertEqual(focused, ["extrude1"])

    def test_old_entry_without_count(self):
        model3d = [{"type": "nodes", "graph": {}}, {"type": "extrude"}, {"type": "extrude"}]
        self.assertEqual(self.nv.graph_span(model3d), (1, 3))
        model3d[0]["count"] = 1
        self.assertEqual(self.nv.split_part(model3d), ([{"type": "extrude"}], [{"type": "extrude"}]))
        model3d[0]["count"] = True                               # not a count
        self.assertEqual(self.nv.graph_span(model3d), (1, 3))
        self.assertEqual(self.nv.graph_span([{"type": "extrude"}]), (0, 0))


def _live(panel, kind):
    """The panel's widgets of `kind` now: the cards a change replaced are
    deleted later (deleteLater), so those deletions are run first."""
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    return panel._body.findChildren(kind)


class UserDataTest(unittest.TestCase):
    """User Data: controls bound to a node-made part's inputs (user_data.py,
    user_data_panel.py), added from the Nodes view, saved with the graph."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.ud = _module("user_data")
        cls.nv = _module("node_view")

    def setUp(self):
        from cnc_ui.design_feed import DesignFeed
        from cnc_ui.nccam import design
        from cnc_ui.plugins import DesignApi

        self.feed = DesignFeed()
        self.feed.publish(design.to_dict(design.Design()))
        self.feed.model3dRequested.connect(self._apply)
        self.plugin = types.SimpleNamespace(context=types.SimpleNamespace(design=DesignApi(self.feed, ["design"])))
        doc = dn.DesignNodes()
        for kind in ("plane_xy", "sketch", "rectangle", "extrude", "part", "number"):
            doc.add_node(kind)
        for a, b in (("plane_xy1.plane", "sketch1.plane"), ("sketch1.sketch", "rectangle1.sketch"),
                     ("rectangle1.result", "extrude1.sketch"), ("extrude1.body", "part1.body"),
                     ("number1.out", "rectangle1.height")):
            doc.connect(a, b)
        self.doc = doc
        model3d, _error = self.nv.part_model3d(doc, {}, [])
        self._apply(model3d)

    def _apply(self, model3d):
        self.feed.publish(dict(self.feed.latest(), model3d=model3d))

    def _entry(self):
        return self.feed.latest()["model3d"][0]

    def test_controls_checked(self):
        ud = self.ud
        slider = ud.new_control(self.doc, "rectangle1.width", "slider")
        self.assertEqual((slider["min"], slider["max"], slider["step"]), (0.01, 100.0, 1.0))
        self.assertEqual(slider["label"], "Rectangle width")
        box = ud.new_control(self.doc, "extrude1.operation", "checkbox")
        self.assertEqual((box["off"], box["on"]), ("join", "cut"))
        self.assertEqual(ud.new_control(self.doc, "rectangle1.x", "slider")["min"], -10.0)
        for pin, kind in (("rectangle1.width", "choice"), ("extrude1.operation", "slider"),
                          ("sketch1.plane", "slider"), ("extrude1.body", "number"), ("nope.width", "slider")):
            with self.assertRaises(ud.UserDataError):
                ud.new_control(self.doc, pin, kind)
        for bad in ({"pin": "rectangle1.width", "kind": "slider", "min": 5, "max": 1, "step": 1},
                    {"pin": "rectangle1.width", "kind": "slider", "min": 0, "max": 10, "step": 0},
                    {"pin": "rectangle1.width", "kind": "slider", "min": True, "max": 10, "step": 1},
                    {"pin": "extrude1.operation", "kind": "checkbox", "off": "join", "on": "explode"},
                    "junk"):
            with self.assertRaises(ud.UserDataError):
                ud.check_control(self.doc, bad)
        self.assertEqual(ud.snap(slider, 47.6), 48.0)
        self.assertEqual(ud.snap(slider, 0.2), 0.01)                        # never under its min
        self.assertEqual(ud.snap(slider, 500), 100.0)
        # Saved with the graph; a removed node's control goes.
        controls = ud.add_control([], slider)
        controls = ud.add_control(controls, dict(slider, label="W"))      # same pin and kind: replaced
        self.assertEqual([c["label"] for c in controls], ["W"])
        model3d, _e = self.nv.part_model3d(self.doc, {}, [], (), controls)
        # Read: the number has a card of its own (a Number node) from now on.
        doc, _positions = self.nv.load_graph(model3d)
        self.assertEqual(self.nv.load_user_data(model3d, doc), [dict(controls[0], pin="number2.value")])
        self.assertEqual(doc.links["rectangle1.width"], "number2.out")
        doc.remove_node("number2")
        self.assertEqual(self.nv.load_user_data(model3d, doc), [])

    def test_groups_and_colours(self):
        ud = self.ud
        a, b, c = (ud.new_control(self.doc, pin, "slider") for pin in
                   ("rectangle1.width", "rectangle1.x", "extrude1.distance"))
        controls = [dict(a, group=" Plate ", color=2), dict(b, group="Plate", color=5), dict(c, color=1)]
        controls = ud.load_controls(controls, self.doc)
        self.assertEqual([(x.get("group"), x.get("color")) for x in controls],
                         [("Plate", 2), ("Plate", 2), (None, 1)])           # one colour a group
        self.assertEqual(ud.groups(controls), {"Plate": 2})
        # A colour picked on one of them is the group's.
        controls = ud.replace_control(self.doc, controls, "rectangle1.x", "slider", dict(controls[1], color=4))
        self.assertEqual([x.get("color") for x in controls], [4, 4, 1])
        for bad in ({"group": 3}, {"group": "x" * 41}, {"group": "a\nb"}, {"color": 7}, {"color": True},
                    {"color": "#ff0000"}):
            with self.assertRaises(ud.UserDataError):
                ud.check_control(self.doc, dict(a, **bad))
        from cnc_ui import theme
        self.assertEqual(len(theme.USER_DATA_COLORS), ud.COLORS)

    def test_new_cards_cover_no_other(self):
        ud = self.ud
        controls = [ud.new_control(self.doc, pin, "slider") for pin in
                    ("rectangle1.width", "rectangle1.x", "rectangle1.y", "extrude1.distance")]
        positions = {"rectangle1": [600.0, 100.0], "sketch1": [320.0, 100.0], "extrude1": [900.0, 100.0]}
        self._apply(self.nv.part_model3d(self.doc, positions, [], (), controls)[0])
        doc, placed = self.nv.load_graph(self.feed.latest()["model3d"])
        self.assertEqual(len(placed), 7)
        rects = [(x, y, *ud.card_size(doc.types[n])) for n, (x, y) in placed.items()]
        for i, (x, y, w, h) in enumerate(rects):
            for px, py, pw, ph in rects[:i]:
                self.assertTrue(x + w <= px or px + pw <= x or y + h <= py or py + ph <= y)
        self.assertEqual(self.nv.load_graph(self.feed.latest()["model3d"])[1], placed)    # the same each time

    def test_value_an_input_cant_take(self):
        """Refused at once, with the input that can't take it."""
        ud = self.ud
        controls = [ud.new_control(self.doc, "rectangle1.width", "slider", "Width")]
        controls, made = ud.adopt(self.doc, controls)
        self.assertEqual(made, ["number2"])
        ud.set_value(self.doc, "number2.value", 50)
        with self.assertRaises(dn.NodeError) as caught:
            ud.set_value(self.doc, "number2.value", -5)
        self.assertIn("rectangle1, width", str(caught.exception))
        self.assertEqual(self.doc.values["number2"]["value"], 50.0)

    def test_settings_window(self):
        menu = _module("user_data_menu")
        ud = self.ud
        controls = [dict(ud.new_control(self.doc, "rectangle1.width", "slider", "Width"), group="Plate", color=2),
                    ud.new_control(self.doc, "extrude1.distance", "slider", "Thickness")]
        dialog = menu.SettingsDialog(None, self.doc, controls, controls[1])
        self.assertEqual(dialog.colors.checkedId(), 0)               # the theme's
        dialog.set_group("Plate")
        self.assertEqual(dialog.colors.checkedId(), 3)               # the group's colour
        dialog.fields["min"].setText("x")
        dialog.confirm()
        self.assertIsNone(dialog.value)
        self.assertIn("min", dialog._error.text())
        dialog.fields["min"].setText("2,5")
        dialog.confirm()
        self.assertEqual((dialog.value["min"], dialog.value["group"], dialog.value["color"]), (2.5, "Plate", 2))
        # No range for a choice; still a group and a colour.
        choice = ud.new_control(self.doc, "extrude1.operation", "choice")
        dialog = menu.SettingsDialog(None, self.doc, [choice], choice)
        self.assertEqual(dialog.fields, {})
        dialog.colors.button(5).setChecked(True)
        dialog.confirm()
        self.assertEqual(dialog.value, dict(choice, color=4))
        box = ud.new_control(self.doc, "extrude1.operation", "checkbox")
        dialog = menu.SettingsDialog(None, self.doc, [box], box)
        dialog.fields["on"].setText("explode")
        dialog.confirm()
        self.assertIsNone(dialog.value)

    def test_added_from_the_nodes_view(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtWidgets import QMenu

        editor = self.nv.NodesEditor(self.plugin)
        with mock.patch.object(self.nv, "ask_name", return_value="Plate width"):
            editor.canvas.actionRequested.emit("user_data:slider", "rectangle1.width")
        # Its own card, wired into the input.
        c = editor.canvas
        self.assertEqual(self._entry()["user_data"][0]["pin"], "number2.value")
        self.assertIn({"from": "number2.out", "to": "rectangle1.width"}, self._entry()["graph"]["links"])
        self.assertEqual(c.node_text(c._graph.nodes["number2"]), ("Plate width = 40", "number2.value"))
        self.assertNotIn("value", c._geometry["number2"][1])            # no input on the card
        self.assertEqual(c._label(c._graph.pins["rectangle1.width"]), "width = Plate width")
        # Wired straight into another node.
        c.connectRequested.emit("number2.out", "extrude1.distance")
        self.assertEqual(c._label(c._graph.pins["extrude1.distance"]), "distance = Plate width")
        c.actionRequested.emit("disconnect", "extrude1.distance")
        self.assertNotIn("extrude1.distance", c._pin_marks)
        self.assertEqual(self._entry()["user_data"][0]["label"], "Plate width")
        with mock.patch.object(self.nv, "ask_name", return_value=None):       # Cancel
            editor.canvas.actionRequested.emit("user_data:number", "extrude1.distance")
        self.assertEqual(len(self._entry()["user_data"]), 1)
        # The menus: a number input's controls, nothing for a plane input.
        menu = QMenu()
        editor.canvas._pin_menu_entries(menu, editor.canvas._graph.pins["rectangle1.width"])
        self.assertEqual([a.text() for a in menu.actions()], ["Show in User Data", "Add to User Data"])
        self.assertEqual([a.text() for a in menu.actions()[1].menu().actions()],
                         ["Slider", "Number field", "− / + buttons", "Checkbox"])
        menu = QMenu()
        editor.canvas._pin_menu_entries(menu, editor.canvas._graph.pins["sketch1.plane"])
        self.assertEqual(menu.actions(), [])
        drop = editor.canvas._wire_drop_menu("extrude1.operation", QPointF(0, 0), QPointF(5, 5))
        self.assertIn("Add to User Data", [a.text() for a in drop.actions()])
        drop.close()
        # A wire dropped on the graph: the card goes there.
        with mock.patch.object(self.nv, "ask_name", return_value="Left"):
            editor.canvas.addWiredRequested.emit("rectangle1.x", "user_data", "number", 11.0, 22.0)
        self.assertEqual(self._entry()["positions"]["number3"], [11.0, 22.0])
        # From the Add menu: a card on its own.
        with mock.patch.object(self.nv, "ask_name", return_value="Gap"):
            editor.canvas.addComponentRequested.emit("user_data:slider", 5.0, 300.0)
        self.assertEqual([x["label"] for x in self._entry()["user_data"]], ["Plate width", "Left", "Gap"])
        # A graph edit in the view keeps the controls.
        editor.canvas.valueEdited.emit("extrude1.distance", "12")
        self.assertEqual(self._entry()["user_data"][0]["label"], "Plate width")

    def test_one_value_sets_two_inputs(self):
        """Use User Data: the Extrude's distance also sets an Offset Plane's,
        so the plane starts where the Extrude ends."""
        from PySide6.QtWidgets import QMenu

        ud = self.ud
        self.doc.add_node("offset_plane")
        self.doc.connect("plane_xy1.plane", "offset_plane1.plane")
        self.doc.set_value("extrude1.distance", 5)
        controls = [dict(ud.new_control(self.doc, "extrude1.distance", "slider"), label="Extrude distance"),
                    ud.new_control(self.doc, "extrude1.distance", "number"),
                    ud.new_control(self.doc, "rectangle1.height", "slider")]       # wired: not offered
        model3d, _e = self.nv.part_model3d(self.doc, {"extrude1": [800.0, 300.0]}, [], (), controls)
        self._apply(model3d)
        editor = self.nv.NodesEditor(self.plugin)
        self.assertEqual(editor._user_data_sources("offset_plane1.distance"),
                         [("number2.value", "Extrude distance")])
        self.assertEqual(editor._user_data_sources("extrude1.distance"), [])        # its own value
        self.assertEqual(editor._user_data_sources("offset_plane1.plane"), [])
        menu = QMenu()
        editor.canvas._pin_menu_entries(menu, editor.canvas._graph.pins["offset_plane1.distance"])
        use = next(a for a in menu.actions() if a.text() == "Use User Data")
        self.assertEqual([a.text() for a in use.menu().actions()], ["Extrude distance"])
        use.menu().actions()[0].trigger()
        entry = self._entry()
        doc, positions = self.nv.load_graph(self.feed.latest()["model3d"])
        self.assertEqual(doc.links["extrude1.distance"], "number2.out")
        self.assertEqual(doc.links["offset_plane1.distance"], "number2.out")
        self.assertEqual(doc.values["number2"]["value"], 5.0)
        self.assertEqual(doc.label("number2"), "Extrude distance")
        self.assertEqual(positions["number2"], [510.0, 300.0])
        # Both controls moved to the Number's value; the wired one stays.
        self.assertEqual([c["pin"] for c in entry["user_data"]],
                         ["number2.value", "number2.value", "rectangle1.height"])
        # Changed in User Data: both follow.
        panel = _module("user_data_panel").UserDataPanel(self.plugin)
        panel._set("number2.value", 8.0)
        doc, _p = self.nv.load_graph(self.feed.latest()["model3d"])
        outputs = dn.node_outputs(doc)
        self.assertEqual(outputs["number2.out"], 8.0)
        # A second input takes the same value: no new Number.
        ud.share_control(doc, self.nv.load_user_data(self.feed.latest()["model3d"], doc),
                         "number2.value", "rectangle1.width")
        self.assertEqual(doc.links["rectangle1.width"], "number2.out")
        self.assertNotIn("number3", doc.types)
        with self.assertRaises(ud.UserDataError):
            ud.share_control(doc, [], "number2.value", "rectangle1.x")           # no such control

    def test_panel_controls_change_the_part(self):
        from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton, QSlider

        ud = self.ud
        controls = [dict(ud.new_control(self.doc, "rectangle1.width", "slider"), label="Width"),
                    ud.new_control(self.doc, "extrude1.distance", "stepper"),
                    ud.new_control(self.doc, "extrude1.distance", "number"),
                    ud.new_control(self.doc, "extrude1.operation", "checkbox"),
                    ud.new_control(self.doc, "extrude1.operation", "choice"),
                    ud.new_control(self.doc, "rectangle1.height", "slider")]       # wired
        model3d, _e = self.nv.part_model3d(self.doc, {}, [], (), controls)
        self._apply(model3d)
        panel = _module("user_data_panel").UserDataPanel(self.plugin)
        panel._set("number2.value", 60.0)                                      # as the slider's release
        rect = self.feed.latest()["model3d"][1]["sketch"][0]
        self.assertEqual(rect["p2"][0] - rect["p1"][0], 60.0)
        self.assertEqual(len(self._entry()["user_data"]), 6)
        _live(panel, QCheckBox)[0].setChecked(True)
        # The operation input set (it applies once a target body is wired).
        extrude = next(n for n in self._entry()["graph"]["nodes"] if n["id"] == "extrude1")
        self.assertEqual(extrude["values"]["operation"], "cut")
        plus = [b for b in _live(panel, QPushButton) if b.text() == "+"][0]
        plus.click()
        self.assertEqual(self.feed.latest()["model3d"][1]["distance"], 11.0)
        self.assertEqual(_live(panel, QComboBox)[0].currentText(), "cut")
        # The wired input's slider is off.
        self.assertEqual([s.isEnabled() for s in _live(panel, QSlider)], [True, False])
        # A refused value: said, the part unchanged.
        before = self.feed.latest()["model3d"]
        panel._set("number2.value", -5)
        self.assertEqual(self.feed.latest()["model3d"], before)
        self.assertTrue(panel._message.text())
        # Rename, range, remove.
        with mock.patch.object(self.nv, "ask_name", return_value="Plate width"):
            panel._menu.rename("number2.value", "slider")
        self.assertEqual(self._entry()["user_data"][0]["label"], "Plate width")
        ranged = dict(self._entry()["user_data"][0], min=10.0, max=80.0, step=5.0, group="Plate", color=3)
        with mock.patch.object(_module("user_data_menu"), "ask_settings", return_value=ranged):
            panel._menu.settings("number2.value", "slider")
        self.assertEqual(self._entry()["user_data"][0]["max"], 80.0)
        # Its group's name over it, in the group's colour, after the others.
        from PySide6.QtWidgets import QFrame, QLabel
        from cnc_ui import theme

        titles = [label for label in _live(panel, QLabel) if label.objectName() == "userDataGroup"]
        self.assertEqual([t.text() for t in titles], ["Plate"])
        self.assertIn(theme.USER_DATA_COLORS[3][1], titles[0].styleSheet())
        self.assertIsInstance(panel._cards.itemAt(panel._cards.count() - 2).widget(), QFrame)
        self.assertIs(panel._cards.itemAt(panel._cards.count() - 2).widget(), panel._card_of["number2.value"])
        # Out of User Data: a plain Number with that name, still wired.
        panel._menu.remove("number2.value", "slider")
        self.assertEqual(len(self._entry()["user_data"]), 5)
        doc, _p = self.nv.load_graph(self.feed.latest()["model3d"])
        self.assertEqual((doc.label("number2"), doc.links["rectangle1.width"]), ("Plate width", "number2.out"))

    def test_card_menu(self):
        """One ⋮ button a card: rename, settings, remove."""
        from PySide6.QtWidgets import QMenu, QPushButton

        ud = self.ud
        controls = [ud.new_control(self.doc, "rectangle1.width", "slider"),
                    ud.new_control(self.doc, "extrude1.operation", "choice")]
        self._apply(self.nv.part_model3d(self.doc, {}, [], (), controls)[0])
        panel = _module("user_data_panel").UserDataPanel(self.plugin)
        buttons = _live(panel, QPushButton)
        self.assertEqual([b.text() for b in buttons], ["⋮", "⋮"])
        titles = [t for t, _ in panel.menu_actions("number2.value", "slider")]
        self.assertEqual([t.split()[1] for t in titles], ["Set", "Rename…", "Settings…", "Remove"])
        buttons[0].click()
        menu = panel.findChildren(QMenu)[-1]
        self.assertEqual([a.text() for a in menu.actions()], titles)
        menu.actions()[-1].trigger()
        menu.close()
        self.assertEqual([c["pin"] for c in self._entry()["user_data"]], ["extrude1.operation"])

    def test_small_slider_circle_is_easy_to_take(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        slider = _module("user_data_panel")._Slider()
        slider.setRange(0, 100)
        slider.resize(214, 36)          # 200 px for 100 steps
        slider.setValue(50)
        released = []
        slider.sliderReleased.connect(lambda: released.append(slider.value()))

        def at(x):
            return QPoint(x, 4)         # above the line: the whole row takes it
        QTest.mousePress(slider, Qt.LeftButton, Qt.NoModifier, at(107 + 15))    # beside the circle
        self.assertEqual(slider.value(), 50)        # taken, not moved
        QTest.mouseMove(slider, at(107 + 35))
        self.assertEqual((slider.value(), released), (60, []))
        QTest.mouseRelease(slider, Qt.LeftButton, Qt.NoModifier, at(107 + 35))
        self.assertEqual(released, [60])
        QTest.mouseClick(slider, Qt.LeftButton, Qt.NoModifier, at(27))          # far: it comes there
        self.assertEqual(released, [60, 10])
        QTest.mouseClick(slider, Qt.LeftButton, Qt.NoModifier, at(213))
        self.assertEqual(slider.value(), 100)

    def test_panel_without_a_graph(self):
        from PySide6.QtWidgets import QLabel

        self._apply([])
        panel = _module("user_data_panel").UserDataPanel(self.plugin)
        texts = " ".join(label.text() for label in _live(panel, QLabel))
        self.assertIn("made with nodes", texts)


class RectangleCornersTest(unittest.TestCase):
    """A Rectangle's own fillet / chamfer: all four corners, or a Corner
    Selection's numbers."""

    def _arcs_and_lines(self, d):
        loop = dn.compile_model3d(d)[0]["loops"][0]
        return sum(seg[0] == "A" for seg in loop), sum(seg[0] == "L" for seg in loop)

    def test_fillet_chamfer_and_selection(self):
        d = dn.DesignNodes()
        for node_id, kind in (("p", "plane_xy"), ("s", "sketch"), ("r", "rectangle"), ("sel", "corner_selection"),
                              ("e", "extrude"), ("part", "part")):
            d.add_node(kind, node_id)
        for a, b in (("p.plane", "s.plane"), ("s.sketch", "r.sketch"), ("r.result", "e.sketch"),
                     ("e.body", "part.body")):
            d.connect(a, b)
        self.assertEqual(self._arcs_and_lines(d), (0, 4))            # square
        d.set_value("r.fillet", 5.0)
        self.assertEqual(self._arcs_and_lines(d), (4, 4))            # all four rounded
        d.connect("sel.selection", "r.selection")
        d.set_value("sel.corners", "numbers")
        d.set_value("sel.numbers", "1, 3")
        self.assertEqual(self._arcs_and_lines(d), (2, 4))            # only 1 and 3
        d.set_value("sel.numbers", "5")
        with self.assertRaises(dn.NodeError):
            dn.compile_model3d(d)
        d.set_value("sel.numbers", "2")
        d.set_value("r.chamfer", 2.0)                                # both: refused
        with self.assertRaises(dn.NodeError):
            dn.compile_model3d(d)
        d.set_value("r.fillet", 0.0)
        self.assertEqual(self._arcs_and_lines(d), (0, 5))            # one corner bevelled
        d.set_value("r.chamfer", 25.0)                               # longer than the 20 mm side
        with self.assertRaises(dn.NodeError):
            dn.compile_model3d(d)


class CombineBodiesTest(unittest.TestCase):
    def _two_blocks(self):
        d = dn.DesignNodes()
        for node_id, kind in (("p", "plane_xy"), ("s", "sketch"), ("r", "rectangle"), ("c", "circle"),
                              ("a", "extrude"), ("b", "extrude"), ("m", "combine_bodies"), ("part", "part")):
            d.add_node(kind, node_id)
        for x, y in (("p.plane", "s.plane"), ("s.sketch", "r.sketch"), ("s.sketch", "c.sketch"),
                     ("r.result", "a.sketch"), ("c.result", "b.sketch")):
            d.connect(x, y)
        d.set_value("c.x", 100.0)
        return d

    def test_bodies_combined_into_one(self):
        d = self._two_blocks()
        d.connect("a.body", "m.body")
        d.connect("b.body", "m.body")
        d.connect("m.result", "part.body")
        features = dn.compile_model3d(d)
        self.assertEqual([f["type"] for f in features], ["extrude", "extrude", "combine", "combine"])
        combine, part = features[2], features[3]
        self.assertEqual((combine["bodies"], combine["body"], combine.get("part")), (["a", "b"], "m", None))
        self.assertEqual((part["bodies"], part["body"], part["part"]), (["m"], "part", True))
        # One wire: that body passed on, under the Combine's name.
        d.disconnect_wire("b.body", "m.body")
        self.assertEqual(dn.compile_model3d(d)[2]["bodies"], ["a"])
        # Its eye off: the bodies stay apart.
        d.connect("b.body", "m.body")
        d.set_eye("m", False)
        self.assertTrue(dn.compile_model3d(d)[2]["hidden"])

    def test_part_takes_several_bodies(self):
        d = self._two_blocks()
        d.set_label("part", "Bracket")
        d.remove_node("m")                  # no Combine: the Part combines
        d.connect("a.body", "part.body")
        d.connect("b.body", "part.body")
        part = dn.compile_model3d(d)[-1]
        self.assertEqual((part["bodies"], part["body"], part["name"]), (["a", "b"], "part", "Bracket"))
        d.disconnect("part.body")
        self.assertIn(("error", "part: wire a body into body.", "part.body"), d.problems())

    def test_worker_checks_and_combines(self):
        worker = _module("worker")
        d = self._two_blocks()
        d.remove_node("m")                  # no Combine: the Part combines
        d.connect("a.body", "part.body")
        d.connect("b.body", "part.body")
        ops = worker.check_model3d(dn.compile_model3d(d))
        self.assertEqual((ops[2]["type"], ops[2]["bodies"], ops[2]["body"]), ("combine", ["a", "b"], "part"))
        for bad in ({"type": "combine", "bodies": [], "body": "x"},
                    {"type": "combine", "bodies": ["a"], "body": ""},
                    {"type": "combine", "bodies": "a", "body": "x"},
                    {"type": "combine", "bodies": ["a\n"], "body": "x"},
                    {"type": "combine", "bodies": ["a"] * 101, "body": "x"}):
            with self.assertRaises(worker.InputError, msg=bad):
                worker.check_model3d([bad])
        # Renaming one body (a Part on one wire) needs no kernel; names
        # no longer there are skipped.
        bodies = [["a", "A"], ["c", "C"]]
        self.assertEqual(worker.apply_combine(bodies, {"bodies": ["a"], "body": "part"}),
                         [["part", "A"], ["c", "C"]])
        self.assertIs(worker.apply_combine(bodies, {"bodies": ["gone"], "body": "part"}), bodies)


class CircleRingTest(unittest.TestCase):
    def _doc(self):
        d = dn.DesignNodes()
        for node_id, kind in (("p", "plane_xy"), ("s", "sketch"), ("c", "circle"), ("e", "extrude"),
                              ("part", "part")):
            d.add_node(kind, node_id)
        for a, b in (("p.plane", "s.plane"), ("s.sketch", "c.sketch"), ("c.result", "e.sketch"),
                     ("e.body", "part.body")):
            d.connect(a, b)
        d.set_value("c.diameter", 30.0)
        return d

    def test_ring_adds_the_inner_circle(self):
        d = self._doc()
        self.assertEqual(len(dn.node_outputs(d)["c.result"]["entities"]), 1)        # 0: a plain circle
        d.set_value("c.ring", -5.0)                      # inside
        circles = dn.node_outputs(d)["c.result"]["entities"]
        self.assertEqual([e["r"] for e in circles], [15.0, 10.0])
        d.set_value("c.ring", 500.0)                     # outside: no limit
        self.assertEqual([e["r"] for e in dn.node_outputs(d)["c.result"]["entities"]], [15.0, 515.0])
        self.assertEqual(len(dn.compile_model3d(d)[0]["loops"]), 2)
        d.set_value("c.ring", -5.0)
        # Extruded: one profile with its hole (a tube).
        loops = dn.compile_model3d(d)[0]["loops"]
        self.assertEqual(len(loops), 2)
        # At points: a ring at each one.
        d.add_node("construction", "g")
        d.add_node("rectangle", "r")
        d.connect("s.sketch", "r.sketch")
        d.connect("r.result", "g.sketch")
        d.connect("g.points", "c.points")
        self.assertEqual(sum(1 for e in dn.node_outputs(d)["c.result"]["entities"] if e["kind"] == "circle"), 8)

    def test_ring_too_wide(self):
        d = self._doc()
        d.set_value("c.ring", -15.0)
        with self.assertRaisesRegex(dn.NodeError, "ring: -15 leaves no hole .* keep it above -15"):
            dn.compile_model3d(d)
        d.set_value("c.ring", -14.5)
        dn.compile_model3d(d)


class MergeSketchesTest(unittest.TestCase):
    def test_two_branches_back_into_one_sketch(self):
        # The plate rounded down one branch, its holes (a Construction's
        # circles) down the other: merged, the extrude takes both.
        d = dn.DesignNodes()
        for node_id, kind in (("p", "plane_xy"), ("s", "sketch"), ("r", "rectangle"), ("c", "construction"),
                              ("ci", "circle"), ("f", "sketch_fillet"), ("m", "merge_sketches"),
                              ("e", "extrude"), ("part", "part")):
            d.add_node(kind, node_id)
        for a, b in (("p.plane", "s.plane"), ("s.sketch", "r.sketch"), ("r.result", "c.sketch"),
                     ("c.result", "ci.sketch"), ("c.points", "ci.points"), ("r.result", "f.sketch"),
                     ("ci.result", "m.sketch"), ("f.result", "m.sketch"), ("m.result", "e.sketch"),
                     ("e.body", "part.body")):
            d.connect(a, b)
        d.set_value("c.offset", -4.0)
        d.set_value("ci.diameter", 6.0)
        d.set_value("f.radius", 5.0)
        kinds = [e["kind"] for e in dn.node_outputs(d)["m.result"]["entities"]]
        self.assertEqual(kinds.count("circle"), 4)
        self.assertEqual(kinds.count("arc"), 4)                     # the rounded outline
        self.assertEqual(len(dn.compile_model3d(d)[0]["loops"]), 5)  # the plate and its 4 holes
        # Both wires go into the one sketch pin, in the order wired.
        self.assertEqual(d.multi["m.sketch"], ["ci.result", "f.result"])
        self.assertNotIn("m.sketch", d.links)
        # The same shape down both branches is kept once.
        d.disconnect("m.sketch")
        d.connect("r.result", "m.sketch")
        d.connect("s.sketch", "m.sketch")
        self.assertEqual(len(dn.node_outputs(d)["m.result"]["entities"]), 1)
        # Sketches on two planes can't be merged.
        d.add_node("plane_xz", "xz")
        d.add_node("sketch", "s2")
        d.add_node("circle", "c2")
        d.connect("xz.plane", "s2.plane")
        d.connect("s2.sketch", "c2.sketch")
        d.connect("c2.result", "m.sketch")
        with self.assertRaises(dn.NodeError):
            dn.compile_model3d(d)

    def _merge_doc(self):
        d = dn.DesignNodes()
        for node_id, kind in (("p", "plane_xy"), ("s", "sketch"), ("r", "rectangle"), ("c", "circle"),
                              ("m", "merge_sketches")):
            d.add_node(kind, node_id)
        for a, b in (("p.plane", "s.plane"), ("s.sketch", "r.sketch"), ("s.sketch", "c.sketch")):
            d.connect(a, b)
        return d

    def test_one_pin_takes_several_wires(self):
        d = self._merge_doc()
        # Unwired: the node asks for a sketch; one wire passes it on as it is
        # (while the next is wired, the part still follows).
        self.assertIn(("error", "m: wire a sketch into sketch.", "m.sketch"), d.problems())
        d.connect("r.result", "m.sketch")
        self.assertEqual(d.problems(), [])
        self.assertEqual(dn.node_outputs(d)["m.result"], dn.node_outputs(d)["r.result"])
        d.connect("c.result", "m.sketch")
        kinds = [e["kind"] for e in dn.node_outputs(d)["m.result"]["entities"]]
        self.assertEqual(kinds, ["rect", "circle"])
        # The same output twice is refused; a single input still replaces.
        with self.assertRaisesRegex(dn.NodeError, "already wired"):
            d.connect("c.result", "m.sketch")
        # The canvas draws both wires into the same pin.
        g = d.graph()
        self.assertIn("m.sketch", g.signals["r.result"].pins)
        self.assertIn("m.sketch", g.signals["c.result"].pins)
        # One wire removed, the other kept; a source node removed takes its wire.
        d.disconnect_wire("r.result", "m.sketch")
        self.assertEqual(d.multi["m.sketch"], ["c.result"])
        with self.assertRaises(dn.NodeError):
            d.disconnect_wire("r.result", "m.sketch")
        d.connect("r.result", "m.sketch")
        d.remove_node("c")
        self.assertEqual(d.multi["m.sketch"], ["r.result"])
        d.disconnect("r.result")
        self.assertNotIn("m.sketch", d.multi)

    def test_saved_with_every_wire(self):
        d = self._merge_doc()
        d.connect("r.result", "m.sketch")
        d.connect("c.result", "m.sketch")
        data = d.to_dict()
        self.assertIn({"from": "r.result", "to": "m.sketch"}, data["links"])
        self.assertIn({"from": "c.result", "to": "m.sketch"}, data["links"])
        again = dn.DesignNodes.from_dict(data)
        self.assertEqual(again.multi, {"m.sketch": ["r.result", "c.result"]})
        # The same wire twice in a file is refused.
        data["links"].append({"from": "c.result", "to": "m.sketch"})
        with self.assertRaises(dn.NodeError):
            dn.DesignNodes.from_dict(data)
        # A graph saved when the node had pins a-d opens with those wires on sketch.
        old = d.to_dict()
        old["links"] = [l for l in old["links"] if l["to"] != "m.sketch"]
        old["links"] += [{"from": "r.result", "to": "m.a"}, {"from": "c.result", "to": "m.b"}]
        self.assertEqual(dn.DesignNodes.from_dict(old).multi, {"m.sketch": ["r.result", "c.result"]})


class NodeCardsTest(unittest.TestCase):
    """0.31.0: node names and eyes (model, compile, cards), the User Data
    mark on a driven input, the tabs, and the slider kept while used."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.nv = _module("node_view")

    def _chain(self):
        doc = dn.DesignNodes()
        for kind in ("plane_xy", "sketch", "rectangle", "extrude", "part"):
            doc.add_node(kind)
        for a, b in (("plane_xy1.plane", "sketch1.plane"), ("sketch1.sketch", "rectangle1.sketch"),
                     ("rectangle1.result", "extrude1.sketch"), ("extrude1.body", "part1.body")):
            doc.connect(a, b)
        return doc

    def test_names_and_eyes_saved_and_compiled(self):
        doc = self._chain()
        doc.set_label("extrude1", "  Base plate ")
        self.assertEqual(doc.label("extrude1"), "Base plate")
        self.assertEqual(doc.label("sketch1"), "sketch1")
        for bad in ("x" * (dn.MAX_LABEL + 1), "a\nb", 5):
            with self.assertRaises(dn.NodeError):
                doc.set_label("extrude1", bad)
        self.assertEqual(doc.eye("extrude1"), True)
        self.assertEqual(doc.eye("rectangle1"), False)
        self.assertIsNone(doc.eye("plane_xy1"))
        with self.assertRaises(dn.NodeError):
            doc.set_eye("plane_xy1", True)
        doc.set_eye("extrude1", False)
        doc.set_eye("rectangle1", True)
        again = dn.DesignNodes.from_dict(doc.to_dict())
        self.assertEqual((again.label("extrude1"), again.eye("extrude1"), again.eye("rectangle1")),
                         ("Base plate", False, True))
        feature = dn.compile_model3d(again)[0]
        self.assertEqual((feature["name"], feature["node"], feature["body"], feature["hidden"]),
                         ("Base plate", "extrude1", "extrude1", True))
        self.assertEqual(again.graph().nodes["extrude1"].title, "Base plate")
        for bad in ({"nodes": [{"id": "e", "type": "extrude", "eye": "yes"}]},
                    {"nodes": [{"id": "n", "type": "number", "eye": True}]},
                    {"nodes": [{"id": "n", "type": "number", "label": "x" * 99}]}):
            with self.assertRaises(dn.NodeError):
                dn.DesignNodes.from_dict(bad)
        # The Browser finds the node by its "node" key, whatever its name.
        model3d, _e = self.nv.part_model3d(again, {}, [])
        self.assertEqual(self.nv.node_for_feature(model3d, 1), "extrude1")
        # The eye-on sketch drawn with no node selected.
        lines, fills, _guides, _dots = self.nv.node_sketch_drawing(again)
        self.assertEqual((len(lines), len(fills)), (1, 1))
        again.set_eye("rectangle1", False)
        self.assertEqual(self.nv.node_sketch_drawing(again), ([], [], [], []))

    def test_cards(self):
        from cnc_ui.widgets.node_canvas import NodeCanvas

        canvas = self.nv.DesignNodeCanvas()
        self.assertFalse(canvas.STATUS_DOT or canvas.WIRE_LABELS)
        self.assertTrue(NodeCanvas.STATUS_DOT and NodeCanvas.WIRE_LABELS and not NodeCanvas.RENAME_NODES)
        doc = self._chain()
        canvas.set_eyes({"extrude1": True, "rectangle1": False})
        graph = doc.graph()
        self.assertTrue(canvas.header_button(graph.nodes["extrude1"]).endswith("eye.svg"))
        self.assertTrue(canvas.header_button(graph.nodes["rectangle1"]).endswith("eye_off.svg"))
        self.assertIsNone(canvas.header_button(graph.nodes["plane_xy1"]))
        canvas.set_pin_marks({"rectangle1.width": ("Plate width", "#4f8ff7")})
        canvas.resize(1200, 500)
        canvas.set_graph(graph, canvas.empty_layout())
        canvas.grab()                                    # draws the eye, the mark, no dot / wire names

    def test_editor_eye_rename_and_mark(self):
        from cnc_ui.design_feed import DesignFeed
        from cnc_ui.nccam import design
        from cnc_ui.plugins import DesignApi
        from PySide6.QtCore import QPointF

        feed = DesignFeed()
        feed.publish(design.to_dict(design.Design()))
        feed.model3dRequested.connect(lambda m: feed.publish(dict(feed.latest(), model3d=m)))
        plugin = types.SimpleNamespace(context=types.SimpleNamespace(design=DesignApi(feed, ["design"])))
        doc = self._chain()
        controls = [_module("user_data").new_control(doc, "rectangle1.width", "slider", "Plate width")]
        model3d, _e = self.nv.part_model3d(doc, {"extrude1": [0.0, 0.0]}, [], (), controls)
        feed.publish(dict(feed.latest(), model3d=model3d))
        editor = self.nv.NodesEditor(plugin)
        editor.resize(900, 500)
        c = editor.canvas
        self.assertEqual({k: v[0] for k, v in c._pin_marks.items()}, {"rectangle1.width": "Plate width"})
        c.actionRequested.emit("header_button", "extrude1")             # the eye
        self.assertTrue(feed.latest()["model3d"][1]["hidden"])
        from cnc_ui.widgets import message_dialog

        with mock.patch.object(message_dialog, "ask_text", return_value="Base plate"):
            c.actionRequested.emit("rename_node", "extrude1")
        self.assertEqual(feed.latest()["model3d"][1]["name"], "Base plate")
        self.assertEqual(c._graph.nodes["extrude1"].title, "Base plate")
        # A double tap on a card's title asks for the rename.
        asked = []
        c.actionRequested.connect(lambda action, name: asked.append((action, name)))
        title = c._geometry["extrude1"][0]
        scene = QPointF(title.x() + 40, title.y() + 8)
        point = QPointF(scene.x() * c._zoom + c._pan.x(), scene.y() * c._zoom + c._pan.y())
        self.assertEqual(c._node_at(c._to_scene(point)), "extrude1")
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QMouseEvent

        event = QMouseEvent(QEvent.MouseButtonDblClick, point, point, Qt.LeftButton, Qt.LeftButton,
                            Qt.NoModifier)
        with mock.patch.object(message_dialog, "ask_text", return_value=None):
            c.mouseDoubleClickEvent(event)
        self.assertIn(("rename_node", "extrude1"), asked)

    def test_slider_kept_while_values_change(self):
        from PySide6.QtWidgets import QSlider

        t = UserDataTest("test_panel_controls_change_the_part")
        UserDataTest.setUpClass()
        t.setUp()
        ud = UserDataTest.ud
        controls = [ud.new_control(t.doc, "rectangle1.width", "slider", "Width")]
        model3d, _e = self.nv.part_model3d(t.doc, {}, [], (), controls)
        t._apply(model3d)
        panel = _module("user_data_panel").UserDataPanel(t.plugin)
        slider = _live(panel, QSlider)[0]
        panel._set("number2.value", 60.0)
        self.assertIs(_live(panel, QSlider)[0], slider)                  # the same slider, moved
        self.assertEqual(slider.value(), 60)
        t._apply(model3d)                                                   # as Undo
        self.assertEqual(slider.value(), 40)
        # A double tap on the value types one.
        from cnc_ui.widgets import message_dialog

        with mock.patch.object(message_dialog, "ask_text", return_value=72.5):
            panel._menu.set_value("number2.value")
        self.assertEqual(t._entry()["graph"]["nodes"][-1]["values"]["value"], 72.5)

    def _editor_with_mark(self):
        from cnc_ui.design_feed import DesignFeed
        from cnc_ui.nccam import design
        from cnc_ui.plugins import DesignApi

        feed = DesignFeed()
        feed.publish(design.to_dict(design.Design()))
        feed.model3dRequested.connect(lambda m: feed.publish(dict(feed.latest(), model3d=m)))
        shown = []
        plugin = types.SimpleNamespace(context=types.SimpleNamespace(design=DesignApi(feed, ["design"])),
                                       show_user_data=shown.append)
        doc = self._chain()
        controls = [_module("user_data").new_control(doc, "rectangle1.width", "slider", "Plate width")]
        positions = {n: [300.0 * i, 0.0] for i, n in enumerate(doc.types)}
        model3d, _e = self.nv.part_model3d(doc, positions, [], (), controls)
        feed.publish(dict(feed.latest(), model3d=model3d))
        editor = self.nv.NodesEditor(plugin)
        editor.resize(1400, 500)
        editor.canvas.grab()                              # painted: the marks' chips placed
        return feed, editor, shown

    def test_double_tap_goes_to_user_data(self):
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent

        _feed, editor, shown = self._editor_with_mark()
        c = editor.canvas
        rect, pins = c._geometry["rectangle1"]
        data = c._geometry["number1"][0]
        row = QPointF(rect.x() + 60, pins["width"].y())
        text = QPointF(data.x() + 30, c._geometry["number1"][1]["out"].y())
        self.assertEqual(c.mark_at(row), "rectangle1.width")
        self.assertEqual(c.mark_at(text), "number1.value")
        self.assertIsNone(c.mark_at(QPointF(rect.x() + 60, pins["height"].y())))
        # "width = Plate width": to the value's control. The card's "Plate
        # width = 40": its value, typed in place.
        for scene in (row, text):
            point = QPointF(scene.x() * c._zoom + c._pan.x(), scene.y() * c._zoom + c._pan.y())
            event = QMouseEvent(QEvent.MouseButtonDblClick, point, point, Qt.LeftButton, Qt.LeftButton,
                                Qt.NoModifier)
            c.mouseDoubleClickEvent(event)
        self.assertEqual(shown, ["number1.value"])
        self.assertEqual(c._value_editor.text(), "40")
        c._value_editor.setText("65")
        c._commit_value()
        self.assertEqual(editor._doc.values["number1"]["value"], 65.0)
        self.assertEqual(c.node_text(c._graph.nodes["number1"])[0], "Plate width = 65")
        c.valueEdited.emit("number1.value", "-5")           # the Rectangle can't take it
        self.assertEqual(editor._doc.values["number1"]["value"], 65.0)
        self.assertIn("rectangle1, width", editor._status.text())

    def test_data_card_menu_and_colour(self):
        from PySide6.QtWidgets import QMenu

        feed, editor, shown = self._editor_with_mark()
        c = editor.canvas
        self.assertEqual(c.node_icon_key(c._graph.nodes["number1"]), "glyph:sliders")
        self.assertEqual(c.header_button(c._graph.nodes["number1"]), "more")
        c.actionRequested.emit("header_button", "number1")
        menu = editor.findChildren(QMenu)[-1]
        self.assertEqual([a.text().split()[1] for a in menu.actions()],
                         ["Show", "Set", "Rename…", "Settings…", "Remove"])
        menu.actions()[0].trigger()
        self.assertEqual(shown, ["number1.value"])
        menu.close()
        control = dict(editor._controls[0], color=4, group="Plate")
        with mock.patch.object(_module("user_data_menu"), "ask_settings", return_value=control):
            editor._data_menu.settings("number1.value", "slider")
        from cnc_ui import theme
        color = theme.USER_DATA_COLORS[4][1]
        self.assertEqual(c.wire_color(c._graph.signals["number1.out"]).name(), color)
        self.assertEqual(c.node_color(c._graph.nodes["number1"]).name(), color)
        self.assertEqual(c._pin_marks["rectangle1.width"], ("Plate width", color))
        self.assertEqual(c.node_tag(c._graph.nodes["number1"]), "Plate")
        # A double tap on its title: the value's name.
        with mock.patch.object(self.nv, "ask_name", return_value="Span"):
            c.actionRequested.emit("rename_node", "number1")
        self.assertEqual(c._label(c._graph.pins["rectangle1.width"]), "width = Span")
        # A moved card stays there when the value is changed in the tab.
        c.place("number1", 77.0, 88.0)
        c.layoutChanged.emit()
        self.nv.edit_graph(editor._plugin, lambda doc, _c: doc.set_value("number1.value", 55))
        self.assertEqual(c.layout()["positions"]["number1"], [77.0, 88.0])
        # Its node removed: its control and the marks go with it.
        c.removeNodesRequested.emit(["number1"])
        self.assertEqual((c._pin_marks, editor._controls), ({}, []))
        self.assertNotIn("user_data", feed.latest()["model3d"][0])

    def test_a_value_change_keeps_the_view(self):
        feed, editor, _shown = self._editor_with_mark()
        c = editor.canvas
        c.zoom_by(1.7)
        zoom, pan = c._zoom, QPointF(c._pan)
        # Changed from User Data (a graph saved from elsewhere): reloaded,
        # not fitted.
        def change(doc, _controls):
            doc.set_value("number1.value", 55)
        self.nv.edit_graph(editor._plugin, change)
        self.assertEqual(editor._doc.values["number1"]["value"], 55.0)
        self.assertEqual((c._zoom, c._pan), (zoom, pan))
        c.valueEdited.emit("extrude1.distance", "12")
        self.assertEqual((c._zoom, c._pan), (zoom, pan))

    def test_user_data_focus(self):
        t = UserDataTest("test_panel_controls_change_the_part")
        UserDataTest.setUpClass()
        t.setUp()
        ud = UserDataTest.ud
        controls = [ud.new_control(t.doc, "extrude1.distance", "number", "Thickness"),
                    ud.new_control(t.doc, "rectangle1.width", "slider", "Width")]
        model3d, _e = self.nv.part_model3d(t.doc, {}, [], (), controls)
        t._apply(model3d)
        panel = _module("user_data_panel").UserDataPanel(t.plugin)
        self.assertTrue(panel.focus("number3.value"))
        self.assertIn("2px", panel._card_of["number3.value"].styleSheet())
        self.assertNotIn("2px", panel._card_of["number2.value"].styleSheet())
        self.assertFalse(panel.focus("rectangle1.x"))

    def test_sketch_row_takes_the_sketch_node_name(self):
        c = NodesThen3DToolsTest("test_old_entry_without_count")
        c.setUp()
        case, nv = c.case, c.nv
        c.doc.set_label("sketch1", "mysket")
        model3d, _e = nv.part_model3d(c.doc, {}, [])
        c._apply(model3d)
        self.assertEqual(nv.node_label(model3d, "sketch1"), "mysket")
        self.assertEqual(nv.node_label(model3d, "extrude1"), "extrude1")
        self.assertIsNone(nv.node_label(model3d, "nope"))
        case.plugin.graph_node = lambda i: nv.node_for_feature(case.feed.latest()["model3d"], i)
        case.plugin.sketch_node = lambda i: "sketch1" if case.plugin.graph_node(i) else None
        browser = _module("browser").Browser(case.plugin)
        root = browser.tree.topLevelItem(0)
        sketches = next(root.child(i) for i in range(root.childCount()) if root.child(i).text(0) == "Sketches")
        self.assertEqual(sketches.child(0).text(0), "mysket")

    def test_gizmo_keeps_its_size(self):
        view_mod = _module("view")
        view = view_mod.CadView()
        seen = []
        view._gizmo = types.SimpleNamespace(SetViewport=lambda *v: seen.append(v))
        for w, h in ((1000, 600), (400, 300)):
            view.resize(w, h)
            view._size_gizmo()
            self.assertAlmostEqual(seen[-1][2] * w, view_mod._GIZMO_PX)
            self.assertAlmostEqual(seen[-1][3] * h, view_mod._GIZMO_PX)
        view.resize(100, 100)
        view._size_gizmo()
        self.assertEqual(seen[-1], (0.0, 0.0, 1.0, 1.0))         # never past the view
        view._gizmo = None

    def test_tabs(self):
        from tests import test_cad_kernel_plugin as tk

        tk.SketcherFlowTest.setUpClass()
        case = tk.SketcherFlowTest("test_no_undo_buttons_in_the_panel")
        case.setUp()
        panel = case.ribbon.CadModelPanel(case.plugin)
        self.assertEqual([panel._pages.tabText(i) for i in range(panel._pages.count())], ["Browser", "User Data"])
        panel.show_tab("user_data")
        self.assertIs(panel._pages.currentWidget(), panel.user_data)


if __name__ == "__main__":
    unittest.main()

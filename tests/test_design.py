# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the part designer's model and geometry (cnc_ui/nccam/design*.py).
Run: python -m unittest discover tests"""

import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from cnc_ui.nccam import design as d  # noqa: E402
from cnc_ui.nccam import design_geometry as g  # noqa: E402
from cnc_ui.nccam import materials, planner, simulate  # noqa: E402
from cnc_ui.nccam.heightmap import NO_PART, Grid, nearest  # noqa: E402
from cnc_ui.tool_table import Tool  # noqa: E402


def _data(*features, width=100.0, depth=60.0, thickness=10.0):
    return {"format": "lyemna-design", "version": 1, "name": "test",
            "plate": {"width": width, "depth": depth, "thickness": thickness},
            "features": list(features)}


def _area(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _height(design, x, y, cell=0.1):
    p = design.plate
    grid = Grid.covering(0, 0, p.width, p.depth, cell, margin=1.0)
    return float(nearest(g.heights(design, grid), grid, [(x, y)])[0])


class ValidationTest(unittest.TestCase):
    def test_round_trip(self):
        design = d.from_dict(_data(
            {"kind": "pocket", "shape": {"kind": "rect", "cx": 50, "cy": 30, "width": 20, "depth": 10,
                                         "radius": 2}, "depth": 3, "mirror_x": True},
            {"kind": "hole", "shape": {"kind": "circle", "cx": 10, "cy": 10, "diameter": 5}, "through": True,
             "pattern": {"kind": "linear", "count": 3, "spacing": 20, "angle": 0}},
            {"kind": "through", "shape": {"kind": "polyline", "points": [[70, 5], [90, 5, 0.5], [80, 20]]}},
        ))
        again = d.from_dict(json.loads(json.dumps(d.to_dict(design))))
        self.assertEqual(d.to_dict(again), d.to_dict(design))
        with tempfile.TemporaryDirectory() as tmp:
            path = d.save(design, Path(tmp) / "plate.lyd")
            self.assertEqual(d.to_dict(d.load(path)), d.to_dict(design))
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["plate.lyd"])  # no .tmp left

    def test_refuses_bad_files(self):
        good = _data({"kind": "pocket", "shape": {"kind": "circle", "cx": 5, "cy": 5, "diameter": 4}, "depth": 2})
        bad = []
        for change in (
            lambda x: x.update(format="something"),
            lambda x: x.update(version=99),
            lambda x: x["plate"].update(width=-1),
            lambda x: x["plate"].update(thickness=float("nan")),
            lambda x: x["plate"].update(width=True),
            lambda x: x["features"][0].update(kind="explode"),
            lambda x: x["features"][0]["shape"].update(kind="star"),
            lambda x: x["features"][0]["shape"].update(diameter="5"),
            lambda x: x["features"][0].update(depth=10),  # as deep as the plate
            lambda x: x["features"][0].update(kind="hole", shape={"kind": "rect", "cx": 1, "cy": 1,
                                                                   "width": 2, "depth": 2}),
            lambda x: x["features"][0].update(name="a\nb"),
            lambda x: x["features"][0].update(pattern={"kind": "linear", "count": 10_000}),
            lambda x: x["features"][0].update(pattern={"kind": "spiral"}),
            lambda x: x.update(features=[x["features"][0]] * (d.MAX_FEATURES + 1)),
        ):
            data = copy.deepcopy(good)
            change(data)
            bad.append(data)
        for data in bad:
            with self.subTest(data=str(data)[:120]):
                with self.assertRaises(d.DesignError):
                    d.from_dict(data)

    def test_polyline_checks(self):
        def polyline(points):
            return _data({"kind": "through", "shape": {"kind": "polyline", "points": points}})

        with self.assertRaisesRegex(d.DesignError, "crosses itself"):
            d.from_dict(polyline([[0, 0], [10, 10], [10, 0], [0, 10]]))
        with self.assertRaisesRegex(d.DesignError, "same"):
            d.from_dict(polyline([[0, 0], [0, 0], [10, 0], [5, 5]]))
        with self.assertRaises(d.DesignError):
            d.from_dict(polyline([[i, i * i] for i in range(d.MAX_POINTS + 1)]))

    def test_file_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.lyd"
            path.write_text("{not json")
            with self.assertRaisesRegex(d.DesignError, "not a readable"):
                d.load(path)
            path.write_bytes(b" " * (d.MAX_FILE_BYTES + 1))
            with self.assertRaisesRegex(d.DesignError, "larger"):
                d.load(path)


class ShapeTest(unittest.TestCase):
    def ring(self, shape):
        return g.shape_ring(d.Shape(shape["kind"], {k: v for k, v in shape.items() if k != "kind"}))

    def test_areas(self):
        r = 5.0
        # Arcs are chords at most g.CHORD inside the curve: the area is
        # short by under perimeter x CHORD.
        tolerance = 2 * math.pi * 10 * g.CHORD
        self.assertAlmostEqual(_area(self.ring({"kind": "circle", "cx": 0, "cy": 0, "diameter": 10})),
                               math.pi * r * r, delta=tolerance)
        rect = self.ring({"kind": "rect", "cx": 0, "cy": 0, "width": 20, "depth": 10, "radius": 2, "angle": 30})
        self.assertAlmostEqual(_area(rect), 200 - (4 - math.pi) * 4, delta=tolerance)
        slot = self.ring({"kind": "slot", "x1": 0, "y1": 0, "x2": 10, "y2": 10, "width": 4})
        self.assertAlmostEqual(_area(slot), 4 * math.hypot(10, 10) + math.pi * 4, delta=tolerance)
        hexagon = self.ring({"kind": "polygon", "cx": 0, "cy": 0, "sides": 6, "size": 10, "angle": 0})
        self.assertAlmostEqual(_area(hexagon), 3 * math.sqrt(3) / 2 * 25, delta=1e-6)

    def test_polyline_arc(self):
        # A half disc: a half circle (bulge 1 = 180°) from (5, 0) over the
        # top to (-5, 0), then nearly straight back along the diameter.
        shape = d.Shape("polyline", {"points": [[5, 0, 1.0], [-5, 0, 0.0], [0, -0.001, 0.0]]})
        ring = g.shape_ring(shape)
        self.assertAlmostEqual(_area(ring), math.pi * 25 / 2, delta=math.pi * 5 * g.CHORD + 0.01)
        self.assertGreater(_area(ring), 0)  # counterclockwise


class HeightsTest(unittest.TestCase):
    def test_features_in_order(self):
        design = d.from_dict(_data(
            {"kind": "pocket", "shape": {"kind": "rect", "cx": 30, "cy": 30, "width": 40, "depth": 30}, "depth": 6},
            {"kind": "island", "shape": {"kind": "circle", "cx": 30, "cy": 30, "diameter": 10}, "depth": 2},
            {"kind": "through", "shape": {"kind": "circle", "cx": 80, "cy": 30, "diameter": 10}},
            {"kind": "pocket", "shape": {"kind": "circle", "cx": 30, "cy": 30, "diameter": 4}, "depth": 8},
        ))
        self.assertAlmostEqual(_height(design, 5, 5), 10.0)        # the plate's top
        self.assertAlmostEqual(_height(design, 20, 30), 4.0)       # pocket floor
        self.assertAlmostEqual(_height(design, 33.5, 30), 8.0)     # island
        self.assertAlmostEqual(_height(design, 30, 30), 2.0)       # pocket after the island
        self.assertEqual(_height(design, 80, 30), NO_PART)         # through
        self.assertEqual(_height(design, 150, 30), NO_PART)        # off the plate

    def test_outline_and_hidden(self):
        design = d.from_dict(_data(
            {"kind": "outline", "shape": {"kind": "circle", "cx": 50, "cy": 30, "diameter": 50}},
            {"kind": "through", "shape": {"kind": "circle", "cx": 50, "cy": 30, "diameter": 10}, "hidden": True},
        ))
        self.assertEqual(_height(design, 2, 2), NO_PART)
        self.assertAlmostEqual(_height(design, 50, 30), 10.0)      # hidden: not cut

    def test_patterns_and_mirrors(self):
        linear = d.from_dict(_data({"kind": "hole", "shape": {"kind": "circle", "cx": 10, "cy": 10, "diameter": 4},
                                    "through": True, "pattern": {"kind": "linear", "count": 3, "spacing": 20}}))
        centers = g.feature_centers(linear.features[0], linear.plate)
        np.testing.assert_allclose(centers, [(10, 10), (30, 10), (50, 10)], atol=1e-9)
        circular = d.from_dict(_data({"kind": "hole", "shape": {"kind": "circle", "cx": 70, "cy": 30, "diameter": 4},
                                      "through": True,
                                      "pattern": {"kind": "circular", "count": 4, "angle": 360, "cx": 50, "cy": 30}}))
        centers = g.feature_centers(circular.features[0], circular.plate)
        np.testing.assert_allclose(centers, [(70, 30), (50, 50), (30, 30), (50, 10)], atol=1e-9)
        mirrored = d.from_dict(_data({"kind": "pocket", "shape": {"kind": "circle", "cx": 10, "cy": 15, "diameter": 4},
                                      "depth": 2, "mirror_x": True, "mirror_y": True}))
        centers = sorted(g.feature_centers(mirrored.features[0], mirrored.plate))
        np.testing.assert_allclose(centers, sorted([(10, 15), (90, 15), (10, 45), (90, 45)]), atol=1e-9)


class SmoothMeshTest(unittest.TestCase):
    def test_face_areas_follow_the_shapes(self):
        design = d.from_dict(_data(
            {"kind": "through", "shape": {"kind": "circle", "cx": 30, "cy": 30, "diameter": 20}},
            {"kind": "pocket", "shape": {"kind": "rect", "cx": 75, "cy": 30, "width": 20, "depth": 10}, "depth": 4},
        ))
        for cells in (200, 400):
            with self.subTest(cells=cells):
                mesh = g.smooth_mesh(design, cells)
                v, t = mesh.vertices, mesh.triangles
                area = 0.5 * np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1)
                by_height = {}
                for face_area, tri in zip(area, t):
                    z = v[tri, 2]
                    if np.ptp(z) < 1e-9:  # a flat (top) triangle
                        by_height[round(float(z[0]), 3)] = by_height.get(round(float(z[0]), 3), 0.0) + face_area
                self.assertAlmostEqual(by_height[10.0], 6000 - math.pi * 100 - 200, delta=6000 * 0.003)
                self.assertAlmostEqual(by_height[6.0], 200, delta=2)
                # Closed underneath: the bottom is the outline less the
                # through opening.
                self.assertAlmostEqual(by_height[0.0], 6000 - math.pi * 100, delta=6000 * 0.003)
                np.testing.assert_allclose(v.min(axis=0), (0, 0, 0), atol=0.01)
                np.testing.assert_allclose(v.max(axis=0), (100, 60, 10), atol=0.01)


class NcCamTest(unittest.TestCase):
    def test_design_to_safe_program(self):
        design = d.from_dict(_data(
            {"kind": "outline", "shape": {"kind": "rect", "cx": 50, "cy": 30, "width": 100, "depth": 60, "radius": 8}},
            {"kind": "pocket", "shape": {"kind": "rect", "cx": 40, "cy": 30, "width": 40, "depth": 30, "radius": 4},
             "depth": 4},
            {"kind": "through", "shape": {"kind": "slot", "x1": 80, "y1": 15, "x2": 80, "y2": 45, "width": 8}},
            {"kind": "hole", "shape": {"kind": "circle", "cx": 10, "cy": 10, "diameter": 5}, "through": True,
             "mirror_y": True},
            thickness=8.0,
        ))
        part, features = g.to_ncam(design)
        np.testing.assert_allclose(part.size, (100, 60, 8))
        self.assertEqual(len(features.holes), 2)
        self.assertEqual({r.kind for r in features.regions}, {"pocket", "opening"})
        self.assertEqual(features.floors, [4.0])
        tools = [materials.tool_from_table(t) for t in (Tool(3, 3, 3.175, 0, "1/8 2F"),
                                                       Tool(5, 5, 6.0, 0, "6mm 2F"))]
        setup = planner.Setup(stock_size=planner.fit_stock(part.size))
        ops = planner.default_operations(features, part.size, setup, tools)
        program = planner.plan(part, features, setup, ops, tools)
        checks = simulate.run_checks(program, features.heights, features.grid, program.part_offset)
        self.assertEqual((checks.rapid_hits, checks.gouge_cells), ([], 0))
        # The pocket's floor really is cut: at its centre the stock is at 4 mm.
        stock = checks.stock
        z = float(nearest(stock.heights, stock.grid, [(40 + program.part_offset[0], 30 + program.part_offset[1])])[0])
        self.assertAlmostEqual(z, 4.0, delta=0.05)


class DesignerPanelTest(unittest.TestCase):
    """The designer panel without a screen: edits go through checks, undo,
    placing on the drawing, save / open, and Send to ncCam."""

    @classmethod
    def setUpClass(cls):
        import os  # noqa: PLC0415

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415

        cls.app = QApplication.instance() or QApplication([])

    def test_edit_undo_place_save_send(self):
        from cnc_ui.widgets import design_page  # noqa: PLC0415
        from cnc_ui.widgets.design_canvas import DesignCanvas  # noqa: PLC0415

        panel = design_page.DesignPanel()
        canvas = DesignCanvas()
        canvas.resize(600, 400)
        panel.set_canvas(canvas)
        sent = []
        panel.sendRequested.connect(sent.append)

        panel._shape_combo.setCurrentIndex(list(design_page.SHAPE_NAMES).index("rect"))
        panel._add("pocket")
        panel._add("hole")
        self.assertEqual([f.kind for f in panel.design().features], ["pocket", "hole"])
        self.assertEqual(panel.design().features[1].shape.kind, "circle")  # a hole is a circle

        panel._list.setCurrentRow(0)
        panel._set_shape("width", -5.0)                                     # refused
        self.assertIn("width", panel._message.text())
        self.assertGreater(panel.design().features[0].shape.params["width"], 0)

        panel._start_placing("centre")
        x, y = canvas.snap(37.4, 22.6)                                      # 1 mm snap
        self.assertEqual((x, y), (37.0, 23.0))
        panel._on_point(x, y)
        params = panel.design().features[0].shape.params
        self.assertEqual((params["cx"], params["cy"]), (37.0, 23.0))
        panel.undo()
        self.assertNotEqual(panel.design().features[0].shape.params["cx"], 37.0)
        panel.redo()

        # A project tab keeps the page's state while another shows
        # (Save is the top bar's now: tests/test_project.py).
        state = panel.state()
        other = design_page.DesignPanel()
        other.set_state(state)
        self.assertEqual(d.to_dict(other.design()), d.to_dict(panel.design()))
        self.assertTrue(other.can_undo())

        panel._send()
        self.assertEqual(len(sent), 1)
        part, features = g.to_ncam(sent[0])
        self.assertEqual(len(features.holes), 1)


    def test_escape_cancels_placing(self):
        from cnc_ui.widgets import design_page  # noqa: PLC0415
        from cnc_ui.widgets.design_canvas import DesignCanvas  # noqa: PLC0415

        panel = design_page.DesignPanel()
        canvas = DesignCanvas()
        canvas.resize(600, 400)
        panel.set_canvas(canvas)
        panel._shape_combo.setCurrentIndex(list(design_page.SHAPE_NAMES).index("polyline"))
        panel._add("pocket")
        before = d.to_dict(panel.design())
        undo_depth = len(panel._undo)
        panel._start_placing("points")
        for x, y in ((10.0, 10.0), (60.0, 10.0), (60.0, 40.0)):
            panel._on_point(x, y)
        self.assertNotEqual(d.to_dict(panel.design()), before)
        self.assertEqual(panel._escape.key().toString(), "Esc")
        panel.cancel_placing()                                   # Esc
        self.assertEqual(d.to_dict(panel.design()), before)      # the new points are gone
        self.assertEqual(len(panel._undo), undo_depth)           # and not in Undo either
        self.assertIsNone(panel._placing)
        self.assertFalse(canvas._place)
        self.assertIn("cancelled", panel._message.text())
        # Esc with nothing being drawn: nothing changes.
        panel.cancel_placing()
        self.assertEqual(d.to_dict(panel.design()), before)


if __name__ == "__main__":
    unittest.main()

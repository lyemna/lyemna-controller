# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for ncCam, STEP part to G-code (run: python -m unittest discover tests).

The fixtures in tests/fixtures/nccam are real exports: FreeCAD (bracket,
chamfered, plate, stepped) and the CAD kernel (rounded-chamfers, in metres).
"""

import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui.nccam import gcode, materials, model, planner, simulate  # noqa: E402
from cnc_ui.nccam import step_reader  # noqa: E402
from cnc_ui.nccam.step_reader import StepError, read_step  # noqa: E402
from cnc_ui.tool_table import Tool  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "nccam"
_APP = QApplication.instance() or QApplication([])

SIZES = {
    "bracket": (120, 80, 18),
    "chamfered": (60, 40, 12),
    "plate": (180, 100, 5),
    "rounded-chamfers": (140, 90, 6),
    "stepped": (100, 60, 20),
}
TOOLS = [materials.tool_from_table(t) for t in (
    Tool(1, 1, 3.175, 0.0, 'Single flute 1/8" bit'),
    Tool(3, 3, 6.35, 0.0, '1/4" Compression Bit CL22'),
    Tool(11, 11, 25.0, 0.0, "Surfacing Bit"),
    Tool(8, 8, 3.0, 0.0, "3mm ball 2F"),
)]

_PARTS = {}


def _part(name):
    if name not in _PARTS:
        part = model.orient(read_step(FIXTURES / f"{name}.step"))
        _PARTS[name] = (part, model.analyze(part))
    return _PARTS[name]


def _plan(name, **setup_options):
    part, features = _part(name)
    setup = planner.Setup(stock_size=planner.fit_stock(part.size), **setup_options)
    ops = planner.default_operations(features, part.size, setup, TOOLS)
    program = planner.plan(part, features, setup, ops, TOOLS)
    return part, features, program


def _step_text(data):
    return "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n" + data + "\nENDSEC;\nEND-ISO-10303-21;\n"


class ParserTest(unittest.TestCase):
    def test_entities_strings_and_complex(self):
        entities = step_reader.parse_entities(_step_text(
            "#1 = PRODUCT('it''s', 'a /* not a comment */ b', $, (#2, .T.));\n"
            "/* a comment */ #2 = ( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n"
            "#3 = MEASURE(LENGTH_MEASURE(1.E-07), -2.5e1);"
        ))
        name, args = entities[1]
        self.assertEqual(name, "PRODUCT")
        self.assertEqual(args[0], "it's")
        self.assertEqual(args[1], "a /* not a comment */ b")
        self.assertIsNone(args[2])
        self.assertEqual(args[3], [2, "T"])
        self.assertIsInstance(args[3][0], step_reader.Ref)
        self.assertEqual(entities[2][0], "")
        self.assertEqual([n for n, _ in entities[2][1]], ["LENGTH_UNIT", "NAMED_UNIT", "SI_UNIT"])
        self.assertEqual(entities[3][1], [("LENGTH_MEASURE", [1e-07]), -25.0])

    def test_rejects_bad_input(self):
        with self.assertRaises(StepError):
            step_reader.parse_entities("solid cube\nendsolid\n")  # an STL, not STEP
        with self.assertRaises(StepError):
            step_reader.parse_entities(_step_text("#1 = A(1, `rm -rf`);"))
        with self.assertRaises(StepError):
            step_reader.parse_entities(_step_text("#1 = A(" + "(" * 100 + ")" * 100 + ");"))
        with self.assertRaises(StepError):
            step_reader.parse_entities(_step_text("#1 = A(1, 2"))

    def test_length_units(self):
        def scale(unit):
            return step_reader._Reader(step_reader.parse_entities(_step_text(unit))).scale

        self.assertEqual(scale("#1=( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );"), 1.0)
        self.assertEqual(scale("#1=( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT($,.METRE.) );"), 1000.0)
        self.assertEqual(scale("#1=( CONVERSION_BASED_UNIT('INCH',#2) LENGTH_UNIT() NAMED_UNIT(#3) );"), 25.4)

    def test_free_form_surface_is_refused(self):
        text = (FIXTURES / "chamfered.step").read_text(encoding="latin-1")
        number = re.search(r"#(\d+)\s*=\s*PLANE\(", text).group(1)
        text = re.sub(rf"#{number}\s*=\s*PLANE\([^;]*;",
                      f"#{number} = B_SPLINE_SURFACE_WITH_KNOTS('',1,1,(),.UNSPECIFIED.,.F.,.F.,.F.,(),(),(),(),.UNSPECIFIED.);",
                      text)
        with self.assertRaisesRegex(StepError, "free-form"):
            step_reader.mesh_from_text(text)

    def test_file_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "big.step"
            path.write_bytes(b"x")
            with mock.patch.object(step_reader, "MAX_FILE_BYTES", 0):
                with self.assertRaisesRegex(StepError, "larger"):
                    read_step(path)


class MeshTest(unittest.TestCase):
    def test_fixture_sizes_and_closed_volumes(self):
        for name, size in SIZES.items():
            with self.subTest(name):
                mesh = read_step(FIXTURES / f"{name}.step")
                lo, hi = mesh.bounds
                np.testing.assert_allclose(hi - lo, size, atol=1e-6)
                v, t = mesh.vertices, mesh.triangles
                volume = np.einsum("ij,ij->i", v[t[:, 0]], np.cross(v[t[:, 1]], v[t[:, 2]])).sum() / 6
                # Outward faces: a positive volume, inside the bounding box.
                self.assertGreater(volume, 0)
                self.assertLess(volume, np.prod(size))
                self.assertLess(len(t), 200_000)

    def test_orient(self):
        mesh = read_step(FIXTURES / "stepped.step")
        for side, up in model.SIDES.items():
            with self.subTest(side):
                np.testing.assert_allclose(model.rotation_to_up(up) @ up, (0, 0, 1), atol=1e-12)
                part = model.orient(mesh, up)
                self.assertAlmostEqual(float(part.vertices.min()), 0.0)
        turned = model.orient(mesh, (0, 0, 1), quarter_turns=1)
        np.testing.assert_allclose(turned.size, (60, 100, 20), atol=1e-6)


class AnalyzeTest(unittest.TestCase):
    def test_openings_and_holes(self):
        for name in ("plate",):
            with self.subTest(name):
                _, features = _part(name)
                self.assertEqual(features.count("opening"), 5)
                self.assertEqual(len(features.holes), 4)
                for hole in features.holes:
                    self.assertAlmostEqual(hole.diameter, 6.2, places=3)
                    self.assertTrue(hole.through)

    def test_pocket_step_and_blind_hole(self):
        _, features = _part("stepped")
        self.assertEqual(features.count("pocket"), 1)
        self.assertEqual(features.count("step"), 1)
        (hole,) = features.holes
        self.assertFalse(hole.through)
        self.assertAlmostEqual(hole.diameter, 8.0, places=3)
        self.assertAlmostEqual(hole.depth, 6.0, places=3)

    def test_chamfers_are_sloped_not_steps(self):
        _, features = _part("chamfered")
        self.assertEqual(features.regions, [])
        self.assertEqual(len(features.sloped_faces), 4)

    def test_describe(self):
        _, features = _part("plate")
        lines = dict((text, kind) for kind, text in model.describe(features))
        self.assertIn("5 openings, through", lines)
        self.assertIn("4 holes, Ø6.2 mm through", lines)
        self.assertEqual(lines["Outline, 5 mm cut-out"], "outline")


class MaterialsTest(unittest.TestCase):
    def test_tool_names(self):
        def tool(comment, d=6.0):
            return materials.tool_from_table(Tool(1, 1, d, 0.0, comment))

        self.assertEqual(tool("3mm ball 2F").kind, "ball")
        self.assertEqual(tool("6.2 Drill").kind, "drill")
        self.assertEqual(tool("90° V-bit").kind, "vbit")
        self.assertEqual(tool("Single flute 1/8\" bit").flutes, 1)
        self.assertEqual(tool("end mill 3 flute").flutes, 3)
        self.assertEqual(tool("upcut 6mm CL22").cut_length, 22.0)
        self.assertIsNone(tool("upcut").cut_length)
        self.assertIsNone(tool("no size", 0.0))

    def test_cutting_stays_in_machine_limits(self):
        limits = materials.MachineLimits(max_feed=1500, rpm_min=8000, rpm_max=18000)
        for m in materials.MATERIALS:
            for t in TOOLS:
                with self.subTest(material=m.key, tool=t.number):
                    cut = materials.cutting(m, t, "Balanced", limits)
                    self.assertLessEqual(cut.feed, 1500)
                    self.assertGreaterEqual(cut.rpm, 8000)
                    self.assertLessEqual(cut.rpm, 18000)
                    self.assertGreater(cut.stepdown, 0)
                    self.assertLess(cut.plunge, cut.feed)
        long_tool = materials.tool_from_table(Tool(2, 2, 20.0, 0.0, "CL4"))
        self.assertLessEqual(materials.cutting("foam", long_tool).stepdown, 4.0)


class PlannerTest(unittest.TestCase):
    def test_every_fixture_plans_safely(self):
        for name in SIZES:
            with self.subTest(name):
                part, features, program = _plan(name)
                self.assertTrue(program.paths)
                checks = simulate.run_checks(program, features.heights, features.grid, program.part_offset)
                self.assertEqual(checks.rapid_hits, [])
                self.assertEqual(checks.gouge_cells, 0)

    def test_sloped_faces_finish_does_not_gouge(self):
        part, features = _part("chamfered")
        setup = planner.Setup(stock_size=planner.fit_stock(part.size), quality="Smooth")
        ops = planner.default_operations(features, part.size, setup, TOOLS)
        for op in ops:
            op.enabled = True
        program = planner.plan(part, features, setup, ops, TOOLS)
        self.assertIn("slopes", [p.key for p in program.paths])
        checks = simulate.run_checks(program, features.heights, features.grid, program.part_offset)
        self.assertEqual((checks.gouge_cells, checks.rapid_hits), (0, []))

    def test_order_flatten_first_cut_out_last(self):
        _, _, program = _plan("plate")
        keys = [p.key for p in program.paths]
        self.assertEqual(keys[0], "flatten")
        self.assertEqual(keys[-1], "outline")
        self.assertEqual(program.tool_changes(), len(program.tools()))

    def test_tabs(self):
        _, _, with_tabs = _plan("plate", tab_height=2.0)
        _, _, without = _plan("plate", tabs=False)

        def outline_z(program):
            path = next(p for p in program.paths if p.key == "outline")
            return np.concatenate([s.points[:, 2] for s in path.segments if not s.rapid])

        self.assertTrue(np.isclose(outline_z(with_tabs), 2.0).any())
        self.assertFalse(np.isclose(outline_z(without), 2.0).any())
        self.assertAlmostEqual(float(outline_z(without).min()), -0.3)

    def test_layers_hit_every_floor(self):
        layers = planner._layers(10.0, [4.0, -0.3], 3.0)
        self.assertIn(4.0, [round(z, 9) for z in layers])
        self.assertAlmostEqual(layers[-1], -0.3)
        steps = np.diff([10.0] + layers)
        self.assertTrue((steps < 0).all() and (-steps <= 3.0 + 1e-9).all())

    def test_stock_smaller_than_part(self):
        part, features = _part("plate")
        setup = planner.Setup(stock_size=(10.0, 10.0, 10.0))
        with self.assertRaises(ValueError):
            planner.plan(part, features, setup, [], TOOLS)

    def test_simplify(self):
        line = np.column_stack([np.linspace(0, 10, 101), np.zeros(101)])
        self.assertEqual(len(planner.simplify(line, 0.001)), 2)


class GcodeTest(unittest.TestCase):
    def test_words_and_zero(self):
        _, _, program = _plan("stepped")
        text = gcode.write(program, "MDF")
        allowed = {"G0", "G1", "G4", "G17", "G21", "G40", "G43", "G49", "G64", "G80", "G90", "G94",
                   "M3", "M5", "M6", "M30"}
        for line in text.splitlines():
            if line.startswith("(") or not line:
                continue
            for word in re.findall(r"[A-Z][-+0-9.]+", line):
                self.assertRegex(word, r"^[GMXYZFSTHP]")
                if word[0] in "GM":
                    self.assertIn(word, allowed, line)
        self.assertNotIn("G91", text)
        self.assertTrue(text.rstrip().endswith("M30"))
        # Zero on the stock top: nothing goes above the clearance.
        (_, _), (_, _), (zlo, zhi) = gcode.extents(program)
        self.assertAlmostEqual(zhi, planner.CLEARANCE)
        self.assertLess(zlo, -program.stock_size[2] + 0.01)

    def test_tool_change_then_up_first(self):
        _, _, program = _plan("plate")
        lines = gcode.write(program).splitlines()
        for i, line in enumerate(lines):
            if line.endswith(" M6"):
                self.assertTrue(lines[i + 1].startswith("G43 H"))
                after = next(x for x in lines[i + 2:] if x.startswith("G0"))
                self.assertRegex(after, r"^G0 Z[-0-9.]+$")

    def test_comment_cannot_escape(self):
        self.assertEqual(gcode.comment("a(b) ;M30\nG0 Z-50"), "(a b M30 G0 Z-50)")


class _Bridge(QObject):
    axisLimitsChanged = Signal(dict)
    toolChanged = Signal(int, float, float)

    def read_ini_value(self, section, key):
        return "50" if (section, key) == ("TRAJ", "MAX_LINEAR_VELOCITY") else None


class PageTest(unittest.TestCase):
    def test_wizard_to_saved_program(self):
        from cnc_ui.tool_table import ToolTable
        from cnc_ui.widgets import nccam_page

        with tempfile.TemporaryDirectory() as tmp:
            table_path = Path(tmp) / "tools.tbl"
            table_path.write_text("T3 P3 D6.35 Z+0 ;1/4 end mill\nT11 P11 D25 Z+0 ;Surfacing\n")
            table = ToolTable()
            table.set_path(table_path)
            page = nccam_page.NcCamPage()
            # Deleted here, while the bridge exists: else Qt crashes at exit.
            self.addCleanup(QCoreApplication.sendPostedEvents, None, QEvent.DeferredDelete)
            self.addCleanup(page.deleteLater)
            bridge = self._bridge = _Bridge()       # kept: the page disconnects from it when deleted
            page.bind(bridge, table)
            loaded = []
            page.loadRequested.connect(loaded.append)

            def wait(cond, timeout=120):
                end = time.time() + timeout
                while not cond() and time.time() < end:
                    _APP.processEvents()
                    time.sleep(0.01)
                self.assertTrue(cond())

            page.open_step(FIXTURES / "bracket.step")
            wait(lambda: page._features is not None)
            page._next()
            page._next()
            self.assertEqual(page.current_step(), 2)
            self.assertTrue(page.operations())
            page._next()
            wait(lambda: page.program() is not None)
            self.assertEqual(page.current_step(), 3)
            with mock.patch.object(nccam_page.file_manager, "default_nc_root", lambda: Path(tmp)):
                page._load()
            self.assertEqual(len(loaded), 1)
            saved = Path(loaded[0])
            self.assertEqual(saved.parent.resolve(), (Path(tmp) / "ncCam").resolve())
            self.assertTrue(saved.read_text().rstrip().endswith("M30"))


class SimulationViewTest(unittest.TestCase):
    """The Preview: the real part, and the simulated stock drawn only where
    material is left above it (drawn over the part everywhere, the two
    flickered, and the part looked stepped and open underneath)."""

    def test_surface_states(self):
        from cnc_ui.nccam.heightmap import NO_PART as NO

        part = np.array([[18.0, 18.0, 10.0, NO]])
        stock = np.array([[19.0, 18.05, 10.0, 19.0]])
        states = simulate.surface_states(stock, part)
        self.assertEqual(states.tolist(), [[simulate.SURFACE_STOCK, simulate.SURFACE_PART,
                                            simulate.SURFACE_PART, simulate.SURFACE_STOCK]])
        through = simulate.surface_states(np.array([[0.0, -1.0]]), np.array([[NO, 5.0]]))
        self.assertTrue((through == simulate.SURFACE_THROUGH).all())

    def test_part_reach_covers_wall_edges(self):
        from cnc_ui.nccam.heightmap import NO_PART as NO

        # A cell just off the part's edge, cut exactly to the part beside it,
        # is finished - not a thin rim of material along the wall.
        part = np.array([[5.0, NO, NO]])
        reach = simulate.part_reach(part)
        self.assertEqual(reach.tolist(), [[5.0, 5.0, NO]])
        states = simulate.surface_states(np.array([[5.0, 5.0, 5.0]]), reach)
        self.assertEqual(states.tolist(), [[simulate.SURFACE_PART, simulate.SURFACE_PART,
                                            simulate.SURFACE_STOCK]])

    def test_a_wall_takes_its_highest_corner(self):
        z = np.array([[18.0, 10.0], [18.0, 10.0]])
        states = np.array([[simulate.SURFACE_STOCK, simulate.SURFACE_PART]] * 2, dtype=np.uint8)
        self.assertEqual(simulate.quad_states(z, states).tolist(), [[simulate.SURFACE_STOCK]])
        z = np.array([[5.0, 10.0], [5.0, 12.0]])
        states = np.array([[1, 2], [2, 0]], dtype=np.uint8)
        self.assertEqual(simulate.quad_states(z, states).tolist(), [[0]])

    def test_part_on_grid_matches_the_checks(self):
        part, features, program = _plan("bracket")
        stock = simulate.Stock(program.stock_size)
        heights = simulate.part_on_grid(features.heights, features.grid, program.part_offset, stock.grid)
        self.assertEqual(heights.shape, stock.grid.shape)
        # The part's top is in it; the margin round the stock is off the part.
        self.assertAlmostEqual(float(heights[np.isfinite(heights)].max()), features.top, places=3)
        self.assertFalse(np.isfinite(heights[0, 0]))

    def test_view_draws_only_material_left(self):
        from cnc_ui.theme import NCCAM_STOCK_COLOR
        from cnc_ui.widgets.nccam_view import NcCamView

        part, features, program = _plan("bracket")
        view = NcCamView()
        view.show_part(part.mesh, program.part_offset)
        view.set_layers(part=True, stock=True, sim=True)
        stock = simulate.Stock(program.stock_size)
        heights = simulate.part_on_grid(features.heights, features.grid, program.part_offset, stock.grid)
        view.show_simulation(stock, NCCAM_STOCK_COLOR, heights)
        self.assertTrue(view._actors["part"].GetVisibility())
        poly = view._sim["poly"]
        # Uncut: the whole top is material (the fit stock is 1 mm above the
        # part), with a bottom outside the part's footprint.
        before = poly.GetNumberOfCells()
        self.assertGreater(before, 0)
        for path in program.paths:
            for seg in path.segments:
                if not seg.rapid:
                    stock.cut(seg.points, path.tool)
        view.update_simulation(stock)
        # Cut: only what's left (tabs, corners) is drawn; never under the part.
        after = poly.GetNumberOfCells()
        self.assertLess(after, before / 10)
        z = view._sim["points"][: view._sim["drawn"].size, 2].reshape(view._sim["drawn"].shape)
        reach = view._sim["reach"]
        on = np.isfinite(reach)
        self.assertTrue((z[on] >= reach[on] - 1e-6).all())


if __name__ == "__main__":
    unittest.main()

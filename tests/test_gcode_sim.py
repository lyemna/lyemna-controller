# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ncCam › Simulate a G-code program (cnc_ui/nccam/gcode_sim.py and the
ncCam page's G-code mode)."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cnc_ui.nccam import gcode_sim, materials  # noqa: E402
from cnc_ui.nccam.planner import Setup  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_FLAT6 = materials.CamTool(1, "6mm flat", 6.0, cut_length=10.0)
_FLAT3 = materials.CamTool(2, "3mm flat", 3.0)


def _parsed(rows):
    """parse_gcode_points' shape from [(x, y, z, kind, line, feed)]."""
    return ([r[:3] for r in rows], [r[4] for r in rows], [r[3] for r in rows],
            ["G54"] * len(rows), [r[5] for r in rows])


_TEXT = "\n".join([
    "G21 G90",              # 1
    "T1 M6 (first tool)",   # 2
    "G0 X0 Y0 Z5",          # 3
    "G1 Z-2 F300",          # 4
    "G1 X40",               # 5
    "G0 Z5",                # 6
    "T2",                   # 7
    "M6",                   # 8
    "G0 X10 Y20",           # 9
    "G1 Z-1 F200",          # 10
    "G1 X30",               # 11
    "G0 Z5",                # 12
])
_ROWS = [
    (0, 0, 5, "rapid", 3, 0), (0, 0, -2, "feed", 4, 300), (40, 0, -2, "feed", 5, 300),
    (40, 0, 5, "rapid", 6, 300), (10, 20, 5, "rapid", 9, 300), (10, 20, -1, "feed", 10, 200),
    (30, 20, -1, "feed", 11, 200), (30, 20, 5, "rapid", 12, 200),
]


def _moves(initial=None):
    return gcode_sim.moves_from_parse(_parsed(_ROWS), _TEXT, initial)


class ActiveToolsTest(unittest.TestCase):
    def test_t_then_m6(self):
        tools = gcode_sim.active_tools(_TEXT)
        self.assertIsNone(tools[1])
        self.assertEqual(tools[2], 1)    # the move on an M6 line runs after it
        self.assertEqual(tools[7], 1)    # T alone only selects
        self.assertEqual(tools[8], 2)
        self.assertEqual(tools[12], 2)

    def test_initial_m61_and_comments(self):
        tools = gcode_sim.active_tools("G0 X1\n(T9 M6)\nM61 Q4\nG1 X2 ; T7 M6", initial=3)
        self.assertEqual([tools[n] for n in (1, 2, 3, 4)], [3, 3, 4, 4])

    def test_t_parameter_is_not_guessed(self):
        tools = gcode_sim.active_tools("T#<tool> M6\nG1 X1", initial=5)
        self.assertEqual(tools[2], 5)


class MovesTest(unittest.TestCase):
    def test_tools_per_move(self):
        moves = _moves()
        self.assertEqual(moves.tools, [1, 1, 1, 1, 2, 2, 2, 2])
        self.assertEqual(moves.rapid.tolist(), [True, False, False, True, True, False, False, True])

    def test_refuses_empty_and_invalid(self):
        with self.assertRaises(ValueError):
            gcode_sim.moves_from_parse(_parsed([]), "")
        with self.assertRaises(ValueError):
            gcode_sim.moves_from_parse(_parsed([(float("nan"), 0, 0, "feed", 1, 0)]), "G1")
        with mock.patch.object(gcode_sim, "MAX_MOVES", 3):
            with self.assertRaises(ValueError):
                _moves()

    def test_unknown_tools_are_named(self):
        moves = _moves()
        tools, notes = gcode_sim.resolve_tools(moves, [_FLAT6])
        self.assertIs(tools[1], _FLAT6)
        self.assertEqual(tools[2].diameter, gcode_sim.FALLBACK_DIAMETER)
        self.assertTrue(any("T2" in text for _ok, text in notes))

    def test_no_tool_before_the_first_m6(self):
        moves = gcode_sim.moves_from_parse(_parsed([(0, 0, -1, "feed", 1, 100), (5, 0, -1, "feed", 1, 100)]),
                                           "G1 Z-1 X5")
        tools, notes = gcode_sim.resolve_tools(moves, [_FLAT6])
        self.assertIn(0, tools)
        self.assertTrue(any("before the first tool change" in t for _ok, t in notes))


class FitTest(unittest.TestCase):
    def test_corner_zero_with_edge_cuts(self):
        # Centres from 0 to 40 / 0 to 20: the cut along X0 still starts at
        # the stock's edge, the radius is added on the far side only.
        moves = _moves()
        tools, _ = gcode_sim.resolve_tools(moves, [_FLAT6, _FLAT3])
        setup = gcode_sim.fit_setup(moves, tools)
        self.assertEqual(setup.zero_xy, (0, 0))
        self.assertEqual(setup.zero_z, "top")
        self.assertEqual(setup.stock_size, (43.0, 23.0, 2.0))

    def test_centre_zero(self):
        rows = [(-30, -10, 5, "rapid", 1, 0), (-30, -10, -3, "feed", 1, 100), (30, 10, -3, "feed", 1, 100)]
        moves = gcode_sim.moves_from_parse(_parsed(rows), "T1 M6")
        tools, _ = gcode_sim.resolve_tools(moves, [_FLAT6])
        setup = gcode_sim.fit_setup(moves, tools)
        self.assertEqual(setup.zero_xy, (1, 1))
        self.assertEqual(setup.stock_size, (66.0, 26.0, 3.0))

    def test_bed_zero(self):
        rows = [(0, 0, 25, "rapid", 1, 0), (0, 0, 12, "feed", 1, 100), (20, 0, 12, "feed", 1, 100)]
        moves = gcode_sim.moves_from_parse(_parsed(rows), "T1 M6")
        tools, _ = gcode_sim.resolve_tools(moves, [_FLAT6])
        setup = gcode_sim.fit_setup(moves, tools)
        self.assertEqual(setup.zero_z, "bed")
        self.assertEqual(setup.stock_size[2], 12.0)


class BuildAndCheckTest(unittest.TestCase):
    def _program(self, setup=None):
        moves = _moves()
        tools, notes = gcode_sim.resolve_tools(moves, [_FLAT6, _FLAT3])
        setup = setup or gcode_sim.fit_setup(moves, tools)
        return gcode_sim.build(moves, tools, setup, "test"), notes

    def test_paths_per_tool_in_the_stock_frame(self):
        program, _ = self._program()
        self.assertEqual([p.tool.number for p in program.paths], [1, 2])
        first_cut = next(s for s in program.paths[0].segments if not s.rapid)
        # Zero front left on top: program (0, 0, -2) is stock (0, 0, 0).
        np.testing.assert_allclose(first_cut.points[0], [0, 0, 7])  # from the rapid's end, Z5
        np.testing.assert_allclose(first_cut.points[-1], [40, 0, 0])
        self.assertEqual(first_cut.feed, 300)
        # Every segment starts where the one before ended.
        segs = [s for p in program.paths for s in p.segments]
        for a, b in zip(segs, segs[1:]):
            np.testing.assert_allclose(a.points[-1], b.points[0])

    def test_clean_program(self):
        program, notes = self._program()
        checks = gcode_sim.check(program)
        self.assertEqual(checks.rapid_hits, [])
        self.assertEqual(checks.outside, 0)
        self.assertAlmostEqual(checks.below_bed, 0.0)
        self.assertLess(checks.stock.heights.min(), 2.0)     # material was cut
        lines = gcode_sim.check_lines(program, checks, materials.MachineLimits())
        self.assertIn(("ok", "No fast moves through the material."), lines)

    def test_thin_stock_and_rapid_through_material(self):
        # A 1 mm thick stock with Z0 on the bed: the -2 cut is 2 mm under
        # it, and the rapid at Z5 passes... above, so make the stock tall.
        program, _ = self._program(Setup(stock_size=(43.0, 23.0, 1.0), zero_xy=(0, 0), zero_z="top"))
        checks = gcode_sim.check(program)
        self.assertAlmostEqual(checks.below_bed, 1.0)
        lines = gcode_sim.check_lines(program, checks, materials.MachineLimits())
        self.assertTrue(any(level == "warn" and "under the stock" in text for level, text in lines))
        tall, _ = self._program(Setup(stock_size=(43.0, 23.0, 10.0), zero_xy=(0, 0), zero_z="bed"))
        self.assertTrue(gcode_sim.check(tall).rapid_hits)

    def test_cuts_outside_a_small_stock(self):
        program, _ = self._program(Setup(stock_size=(20.0, 23.0, 2.0), zero_xy=(0, 0), zero_z="top"))
        checks = gcode_sim.check(program)
        self.assertGreater(checks.outside, 0)

    def test_no_interpreter_is_said(self):
        program, _ = self._program()
        lines = gcode_sim.check_lines(program, gcode_sim.check(program), materials.MachineLimits(),
                                      interpreter=False)
        self.assertTrue(any("arcs (G2/G3)" in text for _level, text in lines))

    def test_sample_program(self):
        from cnc_ui.widgets.gcode_interp import parse_gcode_points
        path = _REPO / "nc_files" / "lyemna_logo.nc"
        if not path.exists():
            self.skipTest("sample program not here")
        text = path.read_text(encoding="ascii", errors="replace")
        moves = gcode_sim.moves_from_parse(parse_gcode_points(str(path)), text)
        self.assertEqual(set(moves.tools), {1, 2})
        tools, _ = gcode_sim.resolve_tools(moves, [_FLAT3])
        setup = gcode_sim.fit_setup(moves, tools)
        self.assertEqual((setup.zero_xy, setup.zero_z), ((0, 0), "top"))   # as its header says
        self.assertEqual(setup.stock_size[2], 2.0)


class PageTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from test_nccam import _Bridge

        from cnc_ui.tool_table import ToolTable
        from cnc_ui.widgets import nccam_page
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        table_path = Path(self._tmp.name) / "tools.tbl"
        table_path.write_text("T1 P1 D6 Z+0 ;6mm flat CL10\nT2 P2 D3 Z+0 ;3mm flat\n", encoding="utf-8")
        self.program = Path(self._tmp.name) / "job.ngc"
        lines = _TEXT.splitlines()
        self.program.write_text("\n".join(lines) + "\nM30\n", encoding="ascii")
        table = ToolTable()
        table.set_path(table_path)
        self.page = nccam_page.NcCamPage()
        self.addCleanup(self.page.shutdown)
        self.page.bind(_Bridge(), table)

    def _wait(self, condition):
        end = time.time() + 30
        while not condition() and time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_nothing_loaded(self):
        from cnc_ui.widgets import nccam_page
        self.page.set_loaded_program_source(lambda: None)
        with mock.patch.object(nccam_page, "show_info") as info:
            self.page._simulate_loaded()
        info.assert_called_once()
        self.assertEqual(self.page.source(), "step")

    def test_loaded_program_to_preview_and_load(self):
        self.page.set_loaded_program_source(lambda: str(self.program))
        self.page._simulate_loaded()
        self._wait(lambda: self.page.current_step() == 1)
        self.assertEqual(self.page.source(), "gcode")
        self.assertFalse(self.page._step_buttons[2].isEnabled())     # no Operations
        self.assertTrue(self.page._material_card.isHidden())
        self.assertEqual(self.page._setup.stock_size, (43.0, 23.0, 2.0))
        self.page._next()                                            # Simulate
        self._wait(lambda: self.page.current_step() == 3)
        self.assertEqual([p.tool.number for p in self.page.program().paths], [1, 2])
        self.page._to_end()
        self.assertGreaterEqual(self.page._play["now"], self.page._play["total"])
        loaded = []
        self.page.loadRequested.connect(loaded.append)
        self.page._load()
        self.assertEqual(loaded, [str(self.program)])                # the file itself
        self.page._back()
        self.assertEqual(self.page.current_step(), 1)                # past Operations


if __name__ == "__main__":
    unittest.main()

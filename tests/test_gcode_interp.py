# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the toolpath preview parser's tool-word handling
(cnc_ui/widgets/gcode_interp.py; run: python -m unittest discover tests)."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui.widgets import gcode_interp  # noqa: E402
from cnc_ui.widgets.gcode_interp import strip_tool_words  # noqa: E402

# S235.ngc-like: the tool words that segfaulted the standalone interpreter.
PROGRAM = """( PART NAME=S235 T07 )
G21 G17
G90 G28 Z0
N1 T07 M06
S2534 M03
G90 G54 G00 X-4.307 Y7.176
G43 Z3. H07
G01 Z-3. F62.771
X-1.366 Y4.234 F188.313
G03 X-.8 Y4. I.566 J.566
M61 Q7
G10 L1 P7 Z50
G41 D7 G1 X10
G40 G0 Z25.
T07 M06
M30
"""


class StripToolWordsTest(unittest.TestCase):
    def test_removes_tool_lookups(self):
        for line, expected in (
            ("N1 T07 M06", "N1  M06"),
            ("t1m6", "m6"),
            ("G0X1T7", "G0X1"),
            ("T#<tool> M6", " M6"),
            ("T[#1 + 1]", ""),
            ("G43 Z3. H07", "G43 Z3. "),
            ("G43 Z3. (H07) H07", "G43 Z3. (H07) "),
            ("G43.2 H3", "G43.2 "),
            ("G41 D7 G1 X10", "G41  G1 X10"),
            ("G42 D#<d>", "G42 "),
            ("M61 Q7", " "),
            ("G10 L1 P7 Z50 (set T7)", "(set T7)"),
            ("G10 L10 P7 Z0", ""),
            ("G10 L11 P7 Z0", ""),
        ):
            with self.subTest(line=line):
                self.assertEqual(strip_tool_words(line), expected)

    def test_leaves_the_rest_alone(self):
        for line in (
            "G1 X10 Y5 F100",
            "( T07 H07 in a comment )",
            "G0 X1 ; T5 after a semicolon",
            "#<t1> = 3",
            "#<_h7> = #5400",
            "o<lyemna_tls> call [0]",
            "#1 = [SQRT[4] + ATAN[1]/[2]]",
            "G41.1 D3", "G42.1 D3", "G43.1 Z1",
            "G10 L2 P1 X0 Y0", "G10 L20 P0 Z0",
            "G76 P1 H3 Z-1",
            "M66 P0 L3 Q5",
            "M6",
        ):
            with self.subTest(line=line):
                self.assertEqual(strip_tool_words(line), line)

    def test_preview_copy_keeps_every_line(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "p.ngc"
            source.write_bytes(PROGRAM.replace("\n", "\r\n").encode() + b"(\xe9)\n")
            copy = Path(gcode_interp._preview_copy(source))
            try:
                original = source.read_bytes().split(b"\n")
                cleaned = copy.read_bytes().split(b"\n")
                self.assertEqual(len(cleaned), len(original))
                self.assertIn(b"(\xe9)", cleaned[-2])
                self.assertNotRegex(copy.read_bytes(), rb"(?m)^[^(]*\bT0?7\b")
            finally:
                copy.unlink()


@unittest.skipIf(gcode_interp.gcode is None, "LinuxCNC's gcode module isn't installed")
class PreviewParseTest(unittest.TestCase):
    def test_tool_words_parse_without_crashing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "S235.ngc"
            path.write_text(PROGRAM)
            points, lines, moves, _workspaces, _feeds = gcode_interp.parse_gcode_points(path)
        self.assertTrue(points)
        # Line numbers are the source file's: the arc on line 10, the
        # G41 move on line 13.
        self.assertIn(10, lines)
        self.assertIn(13, lines)
        self.assertIn("arc", moves)


class MotionGroupsTest(unittest.TestCase):
    """LinuxCNC queues one motion per straight move and per whole arc;
    the run progress counts motions with these groups (drill1.ngc stuck
    on its first G03 when it counted points)."""

    def test_an_arc_is_one_motion(self):
        lines = [10, 11, 12, 12, 12, 12, 13]
        kinds = ["rapid", "feed", "arc", "arc", "arc", "arc", "feed"]
        ends, point_motion = gcode_interp.motion_groups(lines, kinds)
        self.assertEqual(ends, [0, 1, 5, 6])
        self.assertEqual(point_motion, [0, 1, 2, 2, 2, 2, 3])

    def test_arcs_on_next_lines_stay_apart(self):
        lines = [5, 5, 6, 6, 7]
        kinds = ["arc", "arc", "arc", "arc", "feed"]
        ends, _ = gcode_interp.motion_groups(lines, kinds)
        self.assertEqual(ends, [1, 3, 4])

    def test_straight_moves_on_one_line_stay_apart(self):
        # G28 makes two moves from one line, as LinuxCNC does.
        ends, _ = gcode_interp.motion_groups([4, 4], ["rapid", "rapid"])
        self.assertEqual(ends, [0, 1])

    def test_empty(self):
        self.assertEqual(gcode_interp.motion_groups([], []), ([], []))

    @unittest.skipIf(gcode_interp.gcode is None, "needs LinuxCNC's gcode module")
    def test_drill1_arc_counts_once(self):
        path = ROOT / "nc_files" / "drill1.ngc"
        if not path.exists():
            self.skipTest("drill1.ngc not here")
        _points, lines, kinds, _w, _f = gcode_interp.parse_gcode_points(str(path))
        ends, point_motion = gcode_interp.motion_groups(lines, kinds)
        first_arc = lines.index(14)
        # Line 14 (G03 I-.55 J0) is one motion however many points it has,
        # and the line after it starts the next one.
        arc_motion = point_motion[first_arc]
        after = lines.index(15)
        self.assertEqual(point_motion[after], arc_motion + 1)
        self.assertEqual(ends[arc_motion], after - 1)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A program's tools in the 3D view: tool per line (resume.tool_per_line),
each tool's colour on its moves and on its rack slot number, and hiding a
tool's moves from that slot number. Also checks nc_files/lyemna_logo.nc."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from cnc_ui import resume
from cnc_ui.theme import SLOT_COLORS

ROOT = Path(__file__).resolve().parent.parent

TWO_TOOLS = """G21 G90
G0 X0 Y0 Z5
T1 M6
G1 Z-1 F100
G1 X10
G1 X10 Y10
G0 Z5
T2 M6 G43 H2
G0 X20 Y0
G1 Z-1
G1 X30
M30
"""


class ToolPerLineTest(unittest.TestCase):
    def test_m6_applies_from_its_own_line(self):
        tools = resume.tool_per_line(TWO_TOOLS.splitlines())
        self.assertEqual(tools[:2], [None, None])
        self.assertEqual(tools[2], 1)           # T1 M6
        self.assertEqual(tools[7], 2)           # T2 M6 G43 H2
        self.assertEqual(tools[10], 2)

    def test_t_alone_and_m61(self):
        lines = ["T3", "G1 X1", "M6", "G1 X2", "M61 Q7", "G1 X3"]
        self.assertEqual(resume.tool_per_line(lines), [None, None, 3, 3, 7, 7])

    def test_comments_and_subroutines(self):
        lines = ["(T9 M6)", "o<s> sub", "T5 M6", "o<s> endsub", "G1 X1"]
        self.assertEqual(resume.tool_per_line(lines), [None] * 5)

    def test_lyemna_logo_uses_two_tools(self):
        path = ROOT / "nc_files" / "lyemna_logo.nc"
        tools = resume.tool_per_line(path.read_text(encoding="ascii").splitlines())
        self.assertEqual(list(dict.fromkeys(t for t in tools if t)), [1, 2])
        text = path.read_text(encoding="ascii")
        # Each tool change turns the tool length and the spindle back on
        # (lyemna_m6.ngc stops the spindle and ends with G49).
        for tool in (1, 2):
            block = text.split(f"T{tool} M6", 1)[1].splitlines()[1:4]
            self.assertEqual(block[0], f"G43 H{tool}")
            self.assertTrue(block[1].endswith("M3"))
            self.assertTrue(block[2].startswith("G4 P"))


class ViewportToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from cnc_ui.widgets.viewport3d import Viewport3DWidget
        cls.view = Viewport3DWidget()
        fd, cls.path = tempfile.mkstemp(suffix=".ngc")
        with os.fdopen(fd, "w") as f:
            f.write(TWO_TOOLS)

    @classmethod
    def tearDownClass(cls):
        os.remove(cls.path)

    def setUp(self):
        self.view._tool_table = None
        self.view._atc_store = None
        self.view.load_gcode_file(self.path)

    def _rack(self, pockets_of, pockets=8):
        """Stand-in tool table and ATC settings: {tool: table pocket}."""
        tools = [SimpleNamespace(number=n, name=f"T{n}", pocket=p, z_offset=0.0,
                                 diameter=0.0)
                 for n, p in pockets_of.items()]
        self.view._tool_table = SimpleNamespace(tools=lambda: tools)
        self.view._atc_store = SimpleNamespace(settings=SimpleNamespace(pockets=pockets))

    def test_tools_outside_the_rack_take_free_colours(self):
        self.assertEqual(self.view._tool_colors, {1: SLOT_COLORS[0], 2: SLOT_COLORS[1]})
        rack = self.view.tool_rack
        self.assertEqual(rack._path_colors, self.view._tool_colors)

    def test_colour_follows_the_slot(self):
        # T2 in slot 3, T1 in slot 1: slot 3's colour, slot 1's colour.
        self._rack({1: 1, 2: 3})
        self.view._update_program_tools()
        self.assertEqual(self.view._tool_colors, {1: SLOT_COLORS[0], 2: SLOT_COLORS[2]})
        # Slot 9 starts the colours over (8 colours); a hand tool takes the
        # first free one.
        self.assertEqual(len(SLOT_COLORS), 8)
        self._rack({1: 9, 2: 20})
        self.view._update_program_tools()
        self.assertEqual(self.view._tool_colors, {1: SLOT_COLORS[0], 2: SLOT_COLORS[1]})
        self._rack({1: 8, 2: 20})
        self.view._update_program_tools()
        self.assertEqual(self.view._tool_colors, {1: SLOT_COLORS[7], 2: SLOT_COLORS[0]})

    def test_cut_moves_take_the_tool_colour(self):
        from cnc_ui.widgets.viewport3d import _hex_to_rgb
        view = self.view
        actor = view.path_actor
        for i, tool in enumerate(view._segment_tools):
            if actor._is_cut[i] and tool in view._tool_colors:
                self.assertEqual(actor._base_colors[i], _hex_to_rgb(view._tool_colors[tool]))

    def test_hide_and_show_a_tool(self):
        view = self.view
        actor = view.path_actor
        tool2 = [i for i, t in enumerate(view._segment_tools) if t == 2]
        self.assertTrue(tool2)
        view.toggle_tool_path(2)
        self.assertEqual(actor._hidden, set(tool2))
        self.assertTrue(all(actor._segment_slots[i] is None for i in tool2))
        drawn = sum(colors.GetNumberOfTuples() for colors in actor._color_arrays)
        self.assertEqual(drawn, actor._segment_count - len(tool2))
        self.assertEqual(view.tool_rack._hidden_paths, {2})
        view.toggle_tool_path(2)
        self.assertEqual(actor._hidden, set())
        view.toggle_tool_path(99)  # not in the program: nothing
        self.assertEqual(view._hidden_tools, set())

    def test_one_tool_takes_its_slot_colour(self):
        self._rack({4: 2})
        fd, path = tempfile.mkstemp(suffix=".ngc")
        with os.fdopen(fd, "w") as f:
            f.write("T4 M6\nG0 X0 Y0 Z5\nG1 Z-1 F100\nG1 X10\nM30\n")
        try:
            self.view.load_gcode_file(path)
        finally:
            os.remove(path)
        self.assertEqual(self.view._tool_colors, {4: SLOT_COLORS[1]})

    def test_no_tool_change_keeps_feed_colour(self):
        fd, path = tempfile.mkstemp(suffix=".ngc")
        with os.fdopen(fd, "w") as f:
            f.write("G0 X0 Y0 Z5\nG1 Z-1 F100\nG1 X10\nM30\n")
        try:
            self.view.load_gcode_file(path)
        finally:
            os.remove(path)
        self.assertEqual(self.view._tool_colors, {})
        actor = self.view.path_actor
        self.assertEqual(actor._base_colors, actor._move_colors)


class GizmoSizeTest(unittest.TestCase):
    """The orientation gizmo stays GIZMO_PX square in the bottom-left
    corner, whatever the view's size (it grew with a large window)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from cnc_ui.widgets.viewport3d import Viewport3DWidget
        cls.view = Viewport3DWidget()

    def test_fixed_pixels_any_size(self):
        view = self.view
        for width, height in ((1600, 1000), (800, 500)):
            view.vtk_widget.resize(width, height)
            view._size_gizmo()
            x0, y0, x1, y1 = view.orientation_widget.GetViewport()
            self.assertEqual((x0, y0), (0.0, 0.0))
            self.assertAlmostEqual(x1 * width, view.GIZMO_PX, places=3)
            self.assertAlmostEqual(y1 * height, view.GIZMO_PX, places=3)


class RackBadgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_badge_colour_and_toggle(self):
        from cnc_ui.widgets.tool_rack import ToolRack
        from PySide6.QtCore import Qt
        rack = ToolRack()
        tools = [SimpleNamespace(number=n, name=f"Tool {n}", pocket=n, z_offset=0.0)
                 for n in (1, 2, 3)]
        rack.set_tools(tools, 99, 3)
        rack.set_program_tools({1: "#14b8a6"}, set())
        slot1, slot3 = rack._slots[0], rack._slots[2]
        self.assertEqual(slot1.path_color, "#14b8a6")
        self.assertIn("#14b8a6", slot1._badge.styleSheet())
        self.assertFalse(slot1._badge.testAttribute(Qt.WA_TransparentForMouseEvents))
        # A tool the program doesn't use: the number lets taps through.
        self.assertIsNone(slot3.path_color)
        self.assertTrue(slot3._badge.testAttribute(Qt.WA_TransparentForMouseEvents))

        toggled = []
        rack.pathToggleRequested.connect(toggled.append)
        slot1._badge.click()
        self.assertEqual(toggled, [1])
        rack.set_program_tools({1: "#14b8a6"}, {1})
        self.assertTrue(slot1.path_hidden)
        self.assertIn("Show", slot1._badge.toolTip())


if __name__ == "__main__":
    unittest.main()

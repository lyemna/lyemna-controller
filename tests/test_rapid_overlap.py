# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A rapid that runs straight over a plunge at the same X/Y (the retract
after a closed contour) is drawn only where the plunge isn't, so the two
colours don't overlap on one line (ToolpathActor._rapid_pieces)."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cnc_ui.widgets.viewport3d import ToolpathActor

# G0 Z10, G0 Z1, G1 Z-2, G1 X10, G1 X0 (back), G0 Z10 (retract over the plunge)
PATH = [(0, 0, 10), (0, 0, 1), (0, 0, -2), (10, 0, -2), (0, 0, -2), (0, 0, 10)]
TYPES = ["rapid", "rapid", "feed", "feed", "feed", "rapid"]


def _drawn(actor, i):
    """Z ranges drawn for segment i."""
    out = []
    for colors, local in actor._segment_slots[i]:
        cells = actor._layers[actor._is_rapid[i]][0]
        ids = cells.GetData()  # (2, a, b) per cell
        a, b = ids.GetValue(3 * local + 1), ids.GetValue(3 * local + 2)
        za, zb = actor._points.GetPoint(a)[2], actor._points.GetPoint(b)[2]
        out.append((min(za, zb), max(za, zb)))
    return out


class RapidOverlapTest(unittest.TestCase):
    def test_retract_stops_at_the_plunge_start(self):
        actor = ToolpathActor(PATH, TYPES)
        self.assertEqual(_drawn(actor, 4), [(1.0, 10.0)])
        # The plunge and the approach rapid are untouched.
        self.assertEqual(_drawn(actor, 1), [(-2.0, 1.0)])
        self.assertEqual(_drawn(actor, 0), [(1.0, 10.0)])

    def test_rapid_inside_a_plunge_is_not_drawn(self):
        path = [(0, 0, 0), (0, 0, -3), (0, 0, -1)]
        actor = ToolpathActor(path, ["rapid", "feed", "rapid"])
        self.assertEqual(actor._segment_slots[1], [])
        actor.set_progress(2)  # repainting a segment with no pieces is fine

    def test_offset_moves_the_clipped_piece(self):
        actor = ToolpathActor(PATH, TYPES)
        actor.set_points([(x + 5, y, z + 1) for x, y, z in PATH])
        self.assertEqual(_drawn(actor, 4), [(2.0, 11.0)])

    def test_other_xy_is_not_clipped(self):
        path = [(0, 0, 1), (0, 0, -2), (5, 0, -2), (5, 0, 10)]
        actor = ToolpathActor(path, ["rapid", "feed", "feed", "rapid"])
        self.assertEqual(_drawn(actor, 2), [(-2.0, 10.0)])


if __name__ == "__main__":
    unittest.main()

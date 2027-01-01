# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The 3D view follows a running program along its whole path.

LinuxCNC's motion_id counts one motion per straight move and one per whole
arc; the preview splits an arc into many points. The progress bound has to
count motions, or it stops on the first G2 / G3 (drill1.ngc stuck on line
14, with the current line and the remaining time frozen).
"""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cnc_ui.widgets.gcode_interp import motion_groups  # noqa: E402
from cnc_ui.widgets.viewport3d import Viewport3DWidget  # noqa: E402

ARC_POINTS = 128


def _view(run_start_segment=0):
    # rapid, plunge, a full circle (one G03 line), then a feed out.
    lines = [10, 11] + [12] * ARC_POINTS + [13]
    kinds = ["rapid", "feed"] + ["arc"] * ARC_POINTS + ["feed"]
    ends, point_motion = motion_groups(lines, kinds)
    return SimpleNamespace(
        _real_run_started=True,
        _motion_id_baseline=None,
        _run_start_segment=run_start_segment,
        _segment_upper_bound=0,
        _motion_ends=ends,
        _point_motion=point_motion,
        toolpath=[(float(i), 0.0, 0.0) for i in range(len(lines))],
    )


def _queue(view, *motion_ids):
    for motion_id in motion_ids:
        Viewport3DWidget._on_motion_id_changed(view, motion_id)
    return view._segment_upper_bound


class RunProgressBoundTest(unittest.TestCase):
    def test_bound_reaches_past_the_arc(self):
        view = _view()
        # Baseline 100 is the rapid; 102 is the arc, 103 the feed after it.
        self.assertEqual(_queue(view, 100, 101), 1)
        self.assertEqual(_queue(view, 102), 1 + ARC_POINTS)
        self.assertEqual(_queue(view, 103), len(view.toolpath) - 1)

    def test_run_from_a_later_line(self):
        # Started at the arc's first point: the first motion seen is the arc.
        view = _view(run_start_segment=2)
        self.assertEqual(_queue(view, 500), 1 + ARC_POINTS)

    def test_never_past_the_path(self):
        view = _view()
        self.assertEqual(_queue(view, 1, 99), len(view.toolpath) - 1)

    def test_without_groups_counts_points(self):
        # A path the groups don't match (not parsed yet) keeps the old count.
        view = _view()
        view._point_motion = []
        self.assertEqual(_queue(view, 7, 9), 2)


if __name__ == "__main__":
    unittest.main()

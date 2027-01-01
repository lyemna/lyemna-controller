# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the job time estimate (run: python -m unittest discover tests)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cnc_ui.widgets import gcode_interp  # noqa: E402
from cnc_ui.widgets.viewport3d import _estimate_point_times, _format_duration  # noqa: E402


class EstimatePointTimesTest(unittest.TestCase):
    def test_feed_and_rapid_moves(self):
        path = [(0, 0, 0), (10, 0, 0), (10, 60, 0)]
        # 10 mm rapid at 20 mm/s = 0.5 s, then 60 mm at 600 mm/min = 6 s.
        times = _estimate_point_times(path, ["rapid", "rapid", "feed"], [0, 0, 600], 20.0)
        self.assertEqual(times.tolist(), [0.0, 0.5, 6.5])

    def test_feed_override_and_velocity_cap(self):
        path = [(0, 0, 0), (60, 0, 0)]
        half = _estimate_point_times(path, ["feed", "feed"], [0, 600], 50.0, 0.5)
        self.assertEqual(half[-1], 12.0)
        # 6000 mm/min = 100 mm/s, capped at 20 mm/s.
        capped = _estimate_point_times(path, ["feed", "feed"], [0, 6000], 20.0)
        self.assertEqual(capped[-1], 3.0)

    def test_unknown_speeds_count_as_zero(self):
        path = [(0, 0, 0), (10, 0, 0), (20, 0, 0)]
        times = _estimate_point_times(path, ["rapid", "rapid", "feed"], [0, 0, 0], 0.0)
        self.assertEqual(times.tolist(), [0.0, 0.0, 0.0])

    def test_empty_and_single_point(self):
        self.assertEqual(len(_estimate_point_times([], [], [], 10.0)), 0)
        self.assertEqual(_estimate_point_times([(0, 0, 0)], ["feed"], [0], 10.0).tolist(), [0.0])


class FormatDurationTest(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(_format_duration(0), "00:00")
        self.assertEqual(_format_duration(65.4), "01:05")
        self.assertEqual(_format_duration(3725), "1:02:05")
        self.assertEqual(_format_duration(-3), "00:00")


class LegacyParserFeedRatesTest(unittest.TestCase):
    def test_records_active_f_word(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.ngc"
            path.write_text("G0 X0 Y0 Z5\nG1 Z0 F300\nX10\nG1 X20 F900\n")
            points, _, move_types, _, feed_rates = gcode_interp._parse_gcode_points_legacy(path)
        self.assertEqual(move_types, ["rapid", "feed", "feed", "feed"])
        self.assertEqual(feed_rates, [0.0, 300.0, 300.0, 900.0])


@unittest.skipIf(gcode_interp.gcode is None, "LinuxCNC gcode module not installed")
class Rs274ParserFeedRatesTest(unittest.TestCase):
    def test_feed_rates_in_mm_per_min(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.ngc"
            path.write_text("G21 G90\nG0 X0 Y0 Z5\nG1 Z0 F600\nG1 X10\nG20\nG1 X1 F10\nM2\n")
            *_, feed_rates = gcode_interp.parse_gcode_points(path)
        self.assertEqual(len(feed_rates), 4)
        for got, want in zip(feed_rates, [0.0, 600.0, 600.0, 254.0]):
            self.assertAlmostEqual(got, want, places=6)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for cnc_ui.tls and the subroutines/lyemna_tls.ngc routine
(run: python -m unittest discover tests)."""

import json
import re
import sys
import tempfile
import unittest
from dataclasses import fields, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui import tls  # noqa: E402

SUBROUTINES = ROOT / "subroutines"
LIMITS = {"X": (0.0, 510.0), "Y": (-840.0, 0.0), "Z": (-200.0, 25.0)}
CALIBRATED = replace(tls.TlsSettings(), sensor_x=480.0, sensor_y=-20.0, z_safe=20.0,
                     z_start=0.0, search_distance=150.0, max_length=120.0,
                     sensor_z=-130.0, calibrated=True)


def _code(text):
    """Code lines, comments and blank lines dropped."""
    lines = (re.sub(r"\([^)]*\)|;.*", "", line).strip() for line in text.splitlines())
    return [line for line in lines if line]


class SettingsTest(unittest.TestCase):
    def test_defaults_are_uncalibrated_and_valid(self):
        settings = tls.TlsSettings().validated(LIMITS)
        self.assertFalse(settings.calibrated)
        self.assertFalse(settings.measure_after_m6)
        CALIBRATED.validated(LIMITS)

    def test_bad_values(self):
        for bad in (
            {"fast_feed": 5}, {"slow_feed": 400}, {"latch_distance": 60},
            {"sensor_x": float("nan")}, {"search_distance": "10"},
            {"calibrated": 1}, {"measure_after_m6": 1},
            {"z_start": 25.0},  # above Safe Z
            {"z_start": -20.0},  # longest tool would reach the sensor
            {"max_length": 200.0},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    replace(CALIBRATED, **bad).validated()

    def test_measure_after_m6_needs_calibration(self):
        with self.assertRaisesRegex(ValueError, "Calibrate"):
            replace(tls.TlsSettings(), measure_after_m6=True).validated()
        replace(CALIBRATED, measure_after_m6=True).validated()

    def test_limits(self):
        for bad in ({"sensor_x": 600.0}, {"sensor_y": 5.0}, {"z_safe": 30.0},
                    {"search_distance": 250.0}):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "outside the machine travel"):
                    replace(CALIBRATED, **bad).validated(LIMITS)

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / tls.SETTINGS_FILE
            tls.save_settings(path, CALIBRATED, LIMITS)
            self.assertEqual(tls.load_settings(path), (CALIBRATED, None))

    def test_bad_file_falls_back_to_uncalibrated(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / tls.SETTINGS_FILE
            for text in ("{", "[]", json.dumps({"fast_feed": "x"})):
                path.write_text(text)
                settings, problem = tls.load_settings(path)
                with self.subTest(text=text):
                    self.assertEqual(settings, tls.TlsSettings())
                    self.assertIn("not calibrated", problem)

    def test_settings_ngc(self):
        text = tls.settings_ngc_text(CALIBRATED)
        self.assertTrue(text.splitlines()[2].startswith(f"o<{tls.SETTINGS_SUB}> sub"))
        self.assertIn("#<_tls_sensor_z> = -130.0000", text)
        self.assertIn("#<_tls_calibrated> = 1", text)
        for f in fields(tls.TlsSettings):
            self.assertIn(f"#<_tls_{f.name}> =", text)

    def test_calls(self):
        self.assertEqual(tls.measure_call(), "o<lyemna_tls> call [0]")
        self.assertEqual(tls.calibrate_call(CALIBRATED, 50), "o<lyemna_tls> call [1] [50.0000]")
        self.assertEqual(tls.parse_known_length(CALIBRATED, " 52,5 "), 52.5)
        for bad in ("", "abc", "0", "-3", "nan", "inf", "121"):
            with self.subTest(text=bad):
                with self.assertRaises(ValueError):
                    tls.parse_known_length(CALIBRATED, bad)


class EventTest(unittest.TestCase):
    def test_parse(self):
        event = tls.parse_event("TLS|op=measured|tool=3.000000|length=52.123400")
        self.assertEqual((event.op, event.values), ("measured", {"tool": 3, "length": 52.1234}))
        event = tls.parse_event("TLS|op=calibrated|tool=1|length=50|sensor_z=-160.25")
        self.assertEqual(event.values["sensor_z"], -160.25)
        for op in ("start", "end"):
            self.assertEqual(tls.parse_event(f"TLS|op={op}").op, op)
        self.assertIsNone(tls.parse_event("TLS|op=start|tool=1"))

    def test_rejects_others(self):
        for text in (
            "TLS|op=calibrated|tool=1|length=50",  # no sensor_z
            "TLS|op=measured|tool=1",
            "TLS|op=erase|tool=1|length=2",
            "TLS|op=measured|tool=1|length=abc",
            "ATC|op=manual|remove=1|insert=2",
            "TLS|op=measured|tool=1|length=2|" + "x=1|" * 80,
            None,
        ):
            with self.subTest(text=text):
                self.assertIsNone(tls.parse_event(text))


class RoutineTest(unittest.TestCase):
    def setUp(self):
        self.text = (SUBROUTINES / f"{tls.ROUTINE_SUB}.ngc").read_text()
        self.code = _code(self.text)

    def test_shape(self):
        self.assertEqual(re.findall(r"^\s*o<(\w+)>\s+sub\b", self.text, re.M), [tls.ROUTINE_SUB])
        self.assertEqual(self.text.strip().splitlines()[-1], "M2")
        self.assertIn(f"o<{tls.SETTINGS_SUB}> call", self.text)

    def test_reads_only_settings_the_ui_writes(self):
        written = {f"_tls_{f.name}" for f in fields(tls.TlsSettings)}
        for name in re.findall(r"#<(_tls_\w+)>", self.text):
            with self.subTest(name=name):
                self.assertIn(name, written)

    def test_spindle_off_before_moving(self):
        first_move = next(i for i, line in enumerate(self.code) if re.search(r"\bG0\b", line))
        self.assertIn("M5", self.code[:first_move])

    def test_rapids_are_machine_coordinates(self):
        for line in self.code:
            if re.search(r"\bG0\b", line):
                with self.subTest(line=line):
                    self.assertRegex(line, r"\bG53\b")

    def test_event_messages_match_the_parser(self):
        messages = re.findall(r"\(DEBUG,\s*(TLS\|[^)]*)\)", self.text)
        self.assertEqual(len(messages), 4)  # start, end, calibrated, measured
        for message in messages:
            sample = re.sub(r"#\d+|#<\w+>", "1.000000", message)
            with self.subTest(message=message):
                self.assertIsNotNone(tls.parse_event(sample), message)

    def test_start_and_end_frame_the_moves(self):
        # The 3D view draws the trace in the TLS colour between them; M66
        # first, so the moves before keep their own colour.
        for name in (tls.ROUTINE_SUB, "lyemna_m6"):
            # Raw lines: _code drops the (DEBUG, ...) messages with comments.
            code = [line.split(";", 1)[0].strip()
                    for line in (SUBROUTINES / f"{name}.ngc").read_text().splitlines()]
            code = [line for line in code if line]
            tag = "TLS" if name == tls.ROUTINE_SUB else "ATC"
            start = code.index(f"(DEBUG, {tag}|op=start)")
            end = code.index(f"(DEBUG, {tag}|op=end)")
            with self.subTest(file=name):
                self.assertEqual(code[start - 1], "M66 E0 L0")
                first_move = next(i for i, line in enumerate(code) if re.search(r"\bG0\b", line))
                self.assertLess(start, first_move)
                self.assertLess(start, end)

    def test_m6_measures_when_asked(self):
        m6 = "\n".join(_code((SUBROUTINES / "lyemna_m6.ngc").read_text()))
        self.assertIn(f"o<{tls.SETTINGS_SUB}> call", m6)
        self.assertRegex(m6, r"#<_tls_measure_after_m6>[^\n]*\n\s*o<lyemna_tls> call \[0\]")


if __name__ == "__main__":
    unittest.main()

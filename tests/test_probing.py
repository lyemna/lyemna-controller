# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for cnc_ui.probing and the subroutines/*.ngc probing routines
(run: python -m unittest discover tests)."""

import json
import re
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui import probing  # noqa: E402

SUBROUTINES = ROOT / "subroutines"


class SettingsTest(unittest.TestCase):
    def test_defaults_are_valid(self):
        probing.ProbeSettings().validated()

    def test_rejects_out_of_range_and_non_numbers(self):
        s = probing.ProbeSettings()
        for bad in (
            {"tip_diameter": -1.0}, {"fast_feed": 99999.0}, {"search_distance": float("nan")},
            {"latch_distance": float("inf")}, {"probe_depth": "3"}, {"x_size": True},
            {"set_xy": 1},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(s, **bad).validated()

    def test_cross_checks(self):
        s = probing.ProbeSettings()
        for bad in (
            {"slow_feed": 200.0, "fast_feed": 200.0},
            {"latch_distance": 6.0, "search_distance": 12.0},
            {"xy_clearance": 20.0, "search_distance": 20.0},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(s, **bad).validated()

    def test_parse_number(self):
        spec = probing.field_spec("tip_diameter")
        self.assertEqual(probing.parse_number(spec, " 1,5 "), 1.5)
        for bad in ("", "abc", "nan", "inf", "1e999"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                probing.parse_number(spec, bad)


class PersistenceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / probing.SETTINGS_FILE

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_file_gives_defaults(self):
        self.assertEqual(probing.load_settings(self.path), (probing.ProbeSettings(), None))

    def test_round_trip(self):
        s = replace(probing.ProbeSettings(), tip_diameter=1.9876, set_z=False)
        probing.save_settings(self.path, s)
        self.assertEqual(probing.load_settings(self.path), (s, None))
        self.assertEqual(list(self.dir.iterdir()), [self.path])  # no temp file left

    def test_bad_files_fall_back_to_defaults(self):
        for content in ("{not json", "[1, 2]", json.dumps({"fast_feed": -5})):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                settings, problem = probing.load_settings(self.path)
                self.assertEqual(settings, probing.ProbeSettings())
                self.assertIsNotNone(problem)

    def test_unknown_keys_ignored(self):
        self.path.write_text(json.dumps({"tip_diameter": 3.0, "evil": "x"}), encoding="utf-8")
        settings, problem = probing.load_settings(self.path)
        self.assertIsNone(problem)
        self.assertEqual(settings.tip_diameter, 3.0)

    def test_save_refuses_invalid(self):
        with self.assertRaises(ValueError):
            probing.save_settings(self.path, replace(probing.ProbeSettings(), slow_feed=500.0))
        self.assertFalse(self.path.exists())

    def test_pendant_settings_file(self):
        path = probing.write_pendant_settings(self.dir, probing.ProbeSettings(), 99)
        text = path.read_text(encoding="utf-8")
        self.assertEqual(path.name, "lyemna_probe_settings.ngc")
        self.assertIn("#<_lps_tip> = 2.0000", text)
        self.assertIn("#<_lps_probe_tool> = 99", text)
        self.assertEqual(_sub_names(text), ["lyemna_probe_settings"])
        for bad_tool in (0, -1, True, "99"):
            with self.subTest(tool=bad_tool), self.assertRaises(ValueError):
                probing.pendant_settings_text(probing.ProbeSettings(), bad_tool)


_ARG = r"\[(-?\d+(?:\.\d{4})?)\]"


class BuildCallTest(unittest.TestCase):
    def test_every_operation_builds(self):
        s = probing.ProbeSettings()
        for op in probing.OPERATIONS:
            with self.subTest(op=op.key):
                line = probing.build_call(op, s, 99)
                self.assertRegex(line, rf"^o<{op.subroutine}> call( {_ARG})+$")
                args = re.findall(_ARG, line)
                expected = 12 + len(op.args) + (2 if op.sizes else 0)
                self.assertEqual(len(args), expected)
                self.assertEqual(args[11], "99")

    def test_flags_and_calibration(self):
        s = replace(probing.ProbeSettings(), set_xy=False, set_z=True, ring_diameter=25.0)
        edge = re.findall(_ARG, probing.build_call(probing.OPERATIONS_BY_KEY["edge_left"], s, 99))
        self.assertEqual(edge[:2], ["2.0000", "20.0000"])
        self.assertEqual(edge[9:11], ["0", "1"])
        self.assertEqual(edge[12:], ["0", "1"])
        cal = re.findall(_ARG, probing.build_call(probing.OPERATIONS_BY_KEY["calibrate"], s, 99))
        self.assertEqual(cal[0], "0.0000")         # raw span: no tip compensation
        self.assertEqual(cal[9:11], ["0", "0"])    # never touches the offsets
        self.assertEqual(cal[-2:], ["25.0000", "25.0000"])

    def test_refuses_bad_input(self):
        op = probing.OPERATIONS_BY_KEY["surface_z"]
        with self.assertRaises(ValueError):
            probing.build_call(op, replace(probing.ProbeSettings(), fast_feed=float("nan")), 99)
        for bad_tool in (0, -3, 1.5, True):
            with self.subTest(tool=bad_tool), self.assertRaises(ValueError):
                probing.build_call(op, probing.ProbeSettings(), bad_tool)


class ResultTest(unittest.TestCase):
    def test_parse(self):
        result = probing.parse_result("PROBE|op=outside_corner|x=-12.500000|y=3.25|z=0.000000")
        self.assertEqual(result.op, "outside_corner")
        self.assertEqual(result.values, {"x": -12.5, "y": 3.25, "z": 0.0})

    def test_rejects_others(self):
        for text in (
            "joint 3 following error", "PROBE|", "PROBE|op=Edge|x=1", "PROBE|op=edge|x=abc",
            "PROBE|op=edge|x=1|import os", "PROBE|op=edge|x=" + "1" * 600, None,
        ):
            with self.subTest(text=text):
                self.assertIsNone(probing.parse_result(text))

    def test_calibration(self):
        self.assertEqual(probing.calibrated_tip_diameter(20.0, 18.02, 18.03), 1.975)
        for args in ((20.0, 18.0, 18.2), (20.0, 20.5, 20.5), (20.0, 1.0, 1.0),
                     (20.0, float("nan"), 18.0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                probing.calibrated_tip_diameter(*args)

    def test_calibration_offset(self):
        s = replace(probing.ProbeSettings(), tip_diameter=2.0, ring_diameter=20.0)
        # Effective 1.975 mm: the probe acts 0.025 mm smaller than its ball.
        self.assertEqual(probing.calibration_offset(s, 18.02, 18.03), -0.025)
        with self.assertRaises(ValueError):  # a 5 mm ball measured as ~2 mm
            probing.calibration_offset(replace(s, tip_diameter=5.0), 18.02, 18.03)

    def test_offset_corrects_the_tip(self):
        s = replace(probing.ProbeSettings(), tip_diameter=2.0, cal_offset=-0.025)
        edge = re.findall(_ARG, probing.build_call(probing.OPERATIONS_BY_KEY["edge_left"], s, 99))
        self.assertEqual(edge[0], "1.9750")
        self.assertIn("#<_lps_tip> = 1.9750", probing.pendant_settings_text(s, 99))
        for bad in ({"cal_offset": 2.5}, {"tip_diameter": 0.5, "cal_offset": -1.0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(s, **bad).validated()


class SettingsPlacementTest(unittest.TestCase):
    def test_every_setting_has_one_home(self):
        # Each number is edited either in Settings > Probe or on the Probe
        # page, never both and never nowhere.
        from cnc_ui.widgets.probe_settings_page import DIALOG_FIELDS, PAGE_FIELDS

        numbers = {f.key for f in probing.NUMBER_FIELDS}
        self.assertEqual(set(DIALOG_FIELDS) | set(PAGE_FIELDS), numbers)
        self.assertFalse(set(DIALOG_FIELDS) & set(PAGE_FIELDS))


# -- static checks of the G-code routines ------------------------------------

def _code_lines(text):
    for raw in text.splitlines():
        line = re.sub(r"\([^)]*\)", "", raw.split(";", 1)[0]).strip()
        if line:
            yield line


def _sub_names(text):
    return re.findall(r"^\s*o<([a-z0-9_]+)>\s+sub\b", text, re.MULTILINE | re.IGNORECASE)


class SubroutineFilesTest(unittest.TestCase):
    def setUp(self):
        # The operator's macros (generated lyemna_macro_<id>.ngc, see
        # macros.py) are their own G-code, not the controller's routines.
        self.files = sorted(p for p in SUBROUTINES.glob("*.ngc")
                            if not p.name.startswith("lyemna_macro_"))

    def test_files_exist_for_every_call(self):
        # Generated at each start, so a fresh copy has no such files yet.
        names = {p.stem for p in self.files} | {"lyemna_atc_settings", "lyemna_atc_pocket", "lyemna_tls_settings"}
        for op in probing.OPERATIONS:
            self.assertIn(op.subroutine, names)
        self.assertIn("pendant_probe_z", names)
        for path in self.files:
            for called in re.findall(r"o<([a-z0-9_]+)>\s+call", path.read_text(), re.I):
                if called != probing.PENDANT_SETTINGS_SUB:  # written by the UI
                    with self.subTest(file=path.name, calls=called):
                        self.assertIn(called, names)

    def test_one_sub_named_like_its_file(self):
        for path in self.files:
            text = path.read_text()
            with self.subTest(file=path.name):
                self.assertEqual(_sub_names(text), [path.stem])
                self.assertRegex(text, rf"o<{path.stem}>\s+endsub")
                self.assertEqual(text.strip().splitlines()[-1].strip(), "M2")

    def test_blocks_balanced_and_brackets_matched(self):
        for path in self.files:
            stack = []
            for line in _code_lines(path.read_text()):
                with self.subTest(file=path.name, line=line):
                    self.assertEqual(line.count("["), line.count("]"))
                    match = re.match(r"^o(\d+)\s+(if|elseif|else|endif)\b", line, re.I)
                    if not match:
                        continue
                    label, word = match.group(1), match.group(2).lower()
                    if word == "if":
                        stack.append(label)
                    else:
                        self.assertTrue(stack and stack[-1] == label)
                        if word == "endif":
                            stack.pop()
            self.assertEqual(stack, [], path.name)

    def test_routines_take_what_the_ui_sends(self):
        # The highest #n a routine reads must match the number of args.
        for op in probing.OPERATIONS:
            text = (SUBROUTINES / f"{op.subroutine}.ngc").read_text()
            used = max(int(n) for n in re.findall(r"#(\d+)\b", "\n".join(_code_lines(text)))
                       if int(n) <= 30)
            expected = 12 + len(op.args) + (2 if op.sizes else 0)
            with self.subTest(op=op.key):
                self.assertEqual(used, expected)

    def test_no_incremental_moves(self):
        # An abort mid-routine must never leave G91 active for the next MDI.
        for path in self.files:
            with self.subTest(file=path.name):
                self.assertNotRegex("\n".join(_code_lines(path.read_text())), r"\bG91\b")

    def test_results_match_the_parser(self):
        for path in self.files:
            for message in re.findall(r"\(DEBUG,\s*(PROBE\|[^)]*)\)", path.read_text()):
                sample = re.sub(r"#<[a-z_]+>", "1.000000", message)
                with self.subTest(file=path.name):
                    result = probing.parse_result(sample)
                    self.assertIsNotNone(result, message)
                    self.assertLessEqual(set(result.values), set(probing.RESULT_LABELS))


if __name__ == "__main__":
    unittest.main()

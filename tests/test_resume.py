# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Start from line: program state scan, arc adjustment, checks and the
resume sequence (cnc_ui/resume.py), and the review dialog."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cnc_ui import resume
from cnc_ui.resume import MachineState, ResumeError

PROGRAM = """%
(test program)
G21 G90 G17
G54
T3 M6
G43 H3
S5000 M3
M8
F7000
G0 X10 Y10 Z5
G1 Z-1
G1 X20
G2 X30 Y20 I10 J0
X40 Y10 I0 J-10
G1 X50
M5 M9
M30
""".splitlines()


def _line_of(text):
    return PROGRAM.index(text) + 1


def _machine(**kw):
    values = dict(homed=True, machine_on=True, tool=3, home_z=0.0)
    values.update(kw)
    return MachineState(**values)


class ScanTest(unittest.TestCase):
    def test_state_before_a_line(self):
        state = resume.scan(PROGRAM, _line_of("G1 X20"))
        self.assertEqual(state.units, "mm")
        self.assertEqual(state.distance, "G90")
        self.assertEqual(state.workspace, "G54")
        self.assertEqual(state.tool, 3)
        self.assertEqual((state.tool_length, state.tool_length_h), ("G43", 3))
        self.assertEqual((state.spindle, state.speed), (1, 5000.0))
        self.assertTrue(state.flood)
        self.assertEqual(state.feed, 7000.0)
        self.assertEqual(state.errors, [])

    def test_line_itself_not_applied(self):
        state = resume.scan(PROGRAM, _line_of("S5000 M3"))
        self.assertIsNone(state.spindle)

    def test_m6_turns_tool_length_off(self):
        # lyemna_m6.ngc ends with G49.
        state = resume.scan(PROGRAM, _line_of("G43 H3"))
        self.assertEqual(state.tool_length, "G49")

    def test_inch_feed_in_mm(self):
        state = resume.scan(["G20", "F10", "G1 X1"], 3)
        self.assertAlmostEqual(state.feed_mm, 254.0)

    def test_comments_and_names_are_not_words(self):
        state = resume.scan(["(S9999 T7 M3)", "#<speed> = 100", "; M8", "G1 X1"], 4)
        self.assertIsNone(state.speed)
        self.assertIsNone(state.selected_tool)
        self.assertIsNone(state.spindle)
        self.assertIsNone(state.flood)

    def test_expression_marked(self):
        state = resume.scan(["S[#1*2] M3", "G1 X1"], 2)
        self.assertIn("S", state.computed)
        self.assertTrue(state.warnings)

    def test_function_letters_are_not_words(self):
        state = resume.scan(["#1 = [SQRT[4]]", "G1 X[ATAN[1]/[1]]", "G1 X1"], 3)
        self.assertIsNone(state.speed)
        self.assertIsNone(state.selected_tool)

    def test_line_out_of_range(self):
        for bad in (0, len(PROGRAM) + 1, True, "3"):
            with self.assertRaises(ResumeError):
                resume.scan(PROGRAM, bad)

    def test_inside_a_block_is_refused(self):
        lines = ["o100 while [#1 LT 3]", "G1 X1", "o100 endwhile", "G1 X2"]
        self.assertTrue(resume.scan(lines, 2).errors)
        state = resume.scan(lines, 4)
        self.assertEqual(state.errors, [])
        self.assertTrue(state.warnings)  # the loop's effect isn't shown

    def test_subroutine_body_skipped(self):
        lines = ["o<s> sub", "M3 S100", "o<s> endsub", "G1 X1"]
        state = resume.scan(lines, 4)
        self.assertIsNone(state.spindle)
        self.assertEqual(state.errors, [])

    def test_cutter_comp_refused(self):
        self.assertTrue(resume.scan(["G41 D1", "G1 X1"], 2).errors)
        self.assertEqual(resume.scan(["G41 D1", "G40", "G1 X1"], 3).errors, [])

    def test_offsets_and_end_refused(self):
        self.assertTrue(resume.scan(["G92 X0", "G1 X1"], 2).errors)
        self.assertTrue(resume.scan(["G10 L20 P1 X0", "G1 X1"], 2).errors)
        self.assertTrue(resume.scan(["M2", "G1 X1"], 2).errors)


class ArcTest(unittest.TestCase):
    # Points: index 0 start, then moves from lines 10, 11, 12 (arc, 3
    # points), 13 (arc, 2 points), 14.
    LINES = [0, 10, 11, 12, 12, 12, 13, 13, 14]
    TYPES = ["rapid", "rapid", "feed", "arc", "arc", "arc", "arc", "arc", "feed"]

    def test_middle_of_arc_moves_to_its_start(self):
        line, note = resume.arc_start_line(self.LINES, self.TYPES, 13)
        self.assertEqual(line, 12)
        self.assertIn("Line 13 is in the middle of an arc", note)
        self.assertIn("line 12", note)

    def test_first_arc_and_lines_unchanged(self):
        for line in (11, 12, 14):
            self.assertEqual(resume.arc_start_line(self.LINES, self.TYPES, line), (line, None))

    def test_start_point(self):
        points = [(float(i), 0.0, -1.0) for i in range(len(self.LINES))]
        spaces = ["G54"] * len(self.LINES)
        self.assertEqual(resume.start_point(points, self.LINES, spaces, 12), (2.0, 0.0, -1.0, "G54"))
        self.assertIsNone(resume.start_point(points, self.LINES, spaces, 99))


class SequenceTest(unittest.TestCase):
    START = (20.0, 10.0, -1.0, "G54")

    def _state(self, text="G1 X20"):
        return resume.scan(PROGRAM, _line_of(text))

    def test_order_and_content(self):
        lines = resume.sequence(self._state(), _machine(tool=1), self.START, 2.0, 400.0)
        self.assertEqual(resume.mdi_lines(lines), [
            "G90 G53 G0 Z0",
            "M6 T3",
            "G43 H3",
            "S5000 M3",
            "G4 P2",
            "M8",
            "G21 G90 G54 G0 X20 Y10",
            "G21 G90 G94 G54 G1 Z-1 F400",
            "G21 G90",
        ])

    def test_lift_first_and_g53(self):
        lines = resume.mdi_lines(resume.sequence(self._state(), _machine(home_z=-2.5), self.START))
        self.assertEqual(lines[0], "G90 G53 G0 Z-2.5")

    def test_no_tool_change_when_loaded(self):
        lines = resume.sequence(self._state(), _machine(tool=3), self.START)
        self.assertFalse(any(line.startswith("M6") for line in lines))

    def test_machine_modes_restored(self):
        lines = resume.sequence(self._state(), _machine(units="inch", incremental=True), self.START)
        self.assertEqual(lines[-1], "G20 G91")

    def test_bad_values_refused(self):
        state = self._state()
        for kwargs in ({"spindle_delay": -1}, {"spindle_delay": 1e9},
                       {"approach_feed": 0}, {"approach_feed": float("nan")}):
            with self.assertRaises(ResumeError):
                resume.sequence(state, _machine(), self.START, **kwargs)
        with self.assertRaises(ResumeError):
            resume.sequence(state, _machine(), (float("inf"), 0.0, 0.0, "G54"))
        with self.assertRaises(ResumeError):
            resume.sequence(state, _machine(), (0.0, 0.0, 0.0, "G53"))

    def test_approach_feed_capped(self):
        self.assertEqual(resume.default_approach_feed(self._state()), resume.APPROACH_FEED_DEFAULT)
        self.assertEqual(resume.default_approach_feed(resume.scan(["F200", "G1 X1"], 2)), 200.0)

    def test_checks(self):
        state = self._state()
        self.assertEqual(resume.check(state, _machine(), self.START), [])
        self.assertTrue(resume.check(state, _machine(homed=False), self.START))
        self.assertTrue(resume.check(state, _machine(machine_on=False), self.START))
        self.assertTrue(resume.check(state, _machine(home_z=None), self.START))
        self.assertTrue(resume.check(state, _machine(), None))


class DialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _dialog(self, machine):
        from cnc_ui.widgets.resume_dialog import ResumeDialog
        state = resume.scan(PROGRAM, _line_of("G1 X20"))
        return ResumeDialog(None, state, machine, SequenceTest.START, "note")

    def test_start_enabled_with_sequence(self):
        dialog = self._dialog(_machine(tool=1))
        self.assertTrue(dialog._start_btn.isEnabled())
        self.assertIn("M6 T3", dialog.lines)
        self.assertIn("M6 T3", dialog._sequence.toPlainText())

    def test_start_disabled_on_problems(self):
        dialog = self._dialog(_machine(homed=False))
        self.assertFalse(dialog._start_btn.isEnabled())
        self.assertEqual(dialog.lines, [])

    def test_delay_updates_sequence(self):
        dialog = self._dialog(_machine())
        dialog._delay.setValue(5.0)
        self.assertIn("G4 P5", dialog.lines)


class BridgeSimTest(unittest.TestCase):
    def test_simulated_run_from_line_starts_at_once(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from cnc_ui.linuxcnc_bridge import LinuxCNCBridge
        bridge = LinuxCNCBridge()
        bridge._simulated = True
        started = []
        bridge.resumeStarted.connect(started.append)
        self.assertTrue(bridge.run_from_line(["G0 X1"], 12))
        self.assertEqual(started, [12])
        with self.assertRaises(ValueError):
            bridge.run_from_line(["G0 X1"], 0)
        snapshot = bridge.machine_snapshot()
        self.assertIsInstance(snapshot, MachineState)


REMAPS = frozenset({"M6", "M26", "M23"})


class SkipSafeLinesTest(unittest.TestCase):
    """The copy LinuxCNC runs from the line: nothing before it may run for
    real while LinuxCNC skips there (remapped codes, subroutine calls)."""

    def test_remapped_codes_from_the_ini_lines(self):
        codes = resume.remapped_codes([
            "M6 modalgroup=6 ngc=lyemna_m6", "m26 modalgroup=10 ngc=x", "G88.1 ngc=y", "T prolog=a",
        ])
        self.assertEqual(codes, {"M6", "M26", "G88.1", "T"})
        with self.assertRaises(ResumeError):
            resume.remapped_codes(["modalgroup=6 ngc=lyemna_m6"])

    def test_sim_ini_remaps(self):
        from pathlib import Path
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from cnc_ui.linuxcnc_bridge import LinuxCNCBridge
        root = Path(__file__).resolve().parents[1]
        for ini in ("lyemna_sim.ini", "lyemna_machine.ini"):
            if not (root / ini).is_file():
                continue        # the real machine's: not in the public copy
            bridge = LinuxCNCBridge(ini_path=str(root / ini), spawn=False)
            self.assertEqual(bridge.remapped_codes(), REMAPS, ini)

    def test_m6_before_the_line_is_removed(self):
        lines, changed, problems = resume.skip_safe_lines(PROGRAM, 11, REMAPS)
        self.assertTrue(changed)
        self.assertEqual(problems, [])
        self.assertEqual(len(lines), len(PROGRAM))
        self.assertEqual(lines[4].strip(), "T3")             # line 5: "T3 M6"
        self.assertEqual(lines[6], PROGRAM[6])               # S5000 M3 stays (LinuxCNC drops it)
        self.assertEqual(lines[10:], PROGRAM[10:])           # the line and after: untouched

    def test_only_before_the_start_line(self):
        program = ["T1 M6", "G1 X1", "T2 M6", "G1 X2"]
        lines, _changed, _ = resume.skip_safe_lines(program, 3, REMAPS)
        self.assertEqual(lines, ["T1", "G1 X1", "T2 M6", "G1 X2"])

    def test_spellings_comments_and_names(self):
        program = [
            "N10 T1 M06 (M6 here)",
            "t2 m 6 ; M6 too",
            "#<m6> = [7 MOD 6]",
            "M61 Q3",
            "M60",
            "M26 G53 G0 Z0",
            "G1 X1",
        ]
        lines, changed, problems = resume.skip_safe_lines(program, 7, REMAPS)
        self.assertTrue(changed)
        self.assertEqual(problems, [])
        self.assertEqual(lines[0], "N10 T1   (M6 here)")
        self.assertEqual(lines[1], "t2   ; M6 too")
        self.assertEqual(lines[2:5], program[2:5])
        self.assertEqual(lines[5], "  G53 G0 Z0")

    def test_calls_emptied_definitions_kept(self):
        program = [
            "o<tc> sub",
            "  T5 M6",
            "  o<other> call",
            "o<tc> endsub",
            "o<tc> call",
            "o100 if [1]",
            "  o<tc> call [2]",
            "o100 endif",
            "G1 X1",
            "o<tc> call",
        ]
        lines, changed, _ = resume.skip_safe_lines(program, 9, REMAPS)
        self.assertTrue(changed)
        self.assertEqual(lines[:4], program[:4])     # the definition runs where it's called later
        self.assertEqual(lines[4], "")
        self.assertEqual(lines[5], "o100 if [1]")
        self.assertEqual(lines[6], "")
        self.assertEqual(lines[9], "o<tc> call")      # after the line: runs as written

    def test_computed_m_code_is_a_problem(self):
        for code in ("M#1", "M[#1+1]", "M#<tc>"):
            _lines, _changed, problems = resume.skip_safe_lines([code, "G1 X1"], 2, REMAPS)
            self.assertEqual(len(problems), 1, code)
        _lines, _changed, problems = resume.skip_safe_lines(["M#1", "G1 X1"], 2, frozenset())
        self.assertEqual(problems, [])

    def test_nothing_to_change(self):
        program = ["G21 G90", "S100 M3", "G1 X1"]
        lines, changed, problems = resume.skip_safe_lines(program, 3, REMAPS)
        self.assertEqual((lines, changed, problems), (program, False, []))
        with self.assertRaises(ResumeError):
            resume.skip_safe_lines(program, 4, REMAPS)

    def test_two_tool_sample_from_the_first_tool(self):
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / "nc_files" / "lyemna_logo.nc"
        program = path.read_text(encoding="ascii").splitlines()
        lines, changed, problems = resume.skip_safe_lines(program, 100, REMAPS)
        self.assertTrue(changed and not problems)
        self.assertEqual(lines[9].strip(), "T1")           # line 10 no longer changes tools
        self.assertEqual(lines[357], "T2 M6")               # tool 2's change still runs
        # From tool 2: neither change runs during the skip.
        lines, _changed, _ = resume.skip_safe_lines(program, 400, REMAPS)
        self.assertEqual((lines[9].strip(), lines[357].strip()), ("T1", "T2"))


class ResumeCopyTest(unittest.TestCase):
    """The bridge writes the copy, and opens the program again after it ran."""

    def setUp(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from cnc_ui.linuxcnc_bridge import LinuxCNCBridge
        self.bridge = LinuxCNCBridge()
        self.addCleanup(self.bridge.shutdown)

    def test_copy_written_privately(self):
        import stat
        from pathlib import Path
        bridge = self.bridge
        bridge._program_path = "/nc/part.ngc"
        path = Path(bridge._write_resume_copy(["T1", "G1 X1"]))
        self.assertEqual(path.name, "part.resume.ngc")
        self.assertEqual(path.read_text(encoding="utf-8"), "T1\nG1 X1\n")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        folder = path.parent
        bridge.shutdown()
        self.assertFalse(folder.exists())

    def test_original_opened_again_after_the_run(self):
        opened = []

        class FakeCommand:
            def program_open(self, path):
                opened.append(path)

            def wait_complete(self):
                return 0

        bridge = self.bridge
        bridge._cmd = FakeCommand()
        bridge._program_path = "/nc/part.ngc"
        bridge._resume_copy = "/tmp/x/part.resume.ngc"
        bridge._last_interp_idle = True
        bridge._set_interp_idle(False)       # the copy runs
        self.assertEqual(opened, [])
        bridge._set_interp_idle(True)        # and ends (or is stopped)
        self.assertEqual(opened, ["/nc/part.ngc"])
        self.assertIsNone(bridge._resume_copy)
        bridge._cmd = None


if __name__ == "__main__":
    unittest.main()

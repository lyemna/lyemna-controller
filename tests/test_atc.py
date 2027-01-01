# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for cnc_ui.atc and the subroutines/lyemna_m6.ngc tool change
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

from cnc_ui import atc, tls  # noqa: E402
from cnc_ui.tool_table import Tool  # noqa: E402

SUBROUTINES = ROOT / "subroutines"
LIMITS = {"X": (0.0, 510.0), "Y": (-840.0, 0.0), "Z": (-200.0, 25.0)}
TAUGHT = replace(atc.AtcSettings(), auto=True, p1_x=20.0, p1_y=-30.0, pitch_x=40.0,
                 z_engage=-120.0, z_safe=0.0)


class SettingsTest(unittest.TestCase):
    def test_defaults_are_manual_and_valid(self):
        settings = atc.AtcSettings().validated(LIMITS)
        self.assertFalse(settings.auto)
        self.assertFalse(settings.in_rack(1))

    def test_automatic_needs_a_taught_rack(self):
        with self.assertRaisesRegex(ValueError, "rack up first"):
            replace(atc.AtcSettings(), auto=True).validated()
        TAUGHT.validated(LIMITS)

    def test_bad_values(self):
        for bad in (
            {"pockets": 0}, {"pockets": 25}, {"pockets": 2.5}, {"pockets": True},
            {"p1_x": float("nan")}, {"engage_feed": 10}, {"clamp_output": 64},
            {"rack_output": 2}, {"use_rack": 1}, {"z_safe": -115.0},
            {"z_clear": "10"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(TAUGHT, **bad).validated()

    def test_same_output_allowed_when_unused(self):
        replace(TAUGHT, use_dedust=False, dedust_output=2).validated()

    def test_limits(self):
        # Pocket 12 at 20 + 11 * 40 = 460: inside 0..510.
        TAUGHT.validated(LIMITS)
        for bad in ({"pitch_x": 50.0}, {"z_engage": -250.0}, {"slide_y": 40.0},
                    {"z_safe": 30.0}, {"manual_goto": True, "change_x": 600.0}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "outside"):
                replace(TAUGHT, **bad).validated(LIMITS)
        # Rack positions don't matter in Manual mode.
        replace(TAUGHT, auto=False, pitch_x=500.0).validated(LIMITS)

    def test_pockets(self):
        self.assertEqual(TAUGHT.pocket_position(1), (20.0, -30.0))
        self.assertEqual(TAUGHT.pocket_position(3), (100.0, -30.0))
        self.assertTrue(TAUGHT.in_rack(12))
        self.assertFalse(TAUGHT.in_rack(13))
        self.assertFalse(TAUGHT.in_rack(99))
        with self.assertRaises(ValueError):
            TAUGHT.pocket_position(13)

    def test_tool_pockets(self):
        tools = [Tool(1, 1), Tool(2, 2), Tool(3, 3), Tool(4, 4), Tool(13, 13), Tool(99, 99)]
        self.assertEqual(sorted(atc.rack_tools(tools, 12)), [1, 2, 3, 4])
        # The first empty pocket, not a new one after the rack.
        self.assertEqual(atc.first_free_pocket(tools, 12), 5)
        no_two = [t for t in tools if t.number != 2]
        self.assertEqual(atc.first_free_pocket(no_two, 12), 2)
        self.assertIsNone(atc.first_free_pocket(tools, 4))  # full
        self.assertEqual(atc.first_hand_pocket(tools, 4), 5)
        self.assertEqual(atc.first_hand_pocket(tools, 12), 14)  # 13 is taken

    def test_parse_number(self):
        self.assertEqual(atc.parse_number(atc.field_spec("pockets"), " 13 "), 13)
        self.assertEqual(atc.parse_number(atc.field_spec("p1_x"), "-12,5"), -12.5)
        for key, bad in (("pockets", "2.5"), ("pockets", "99"), ("p1_x", "nan"), ("p1_x", "x")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                atc.parse_number(atc.field_spec(key), bad)


class PersistenceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / atc.SETTINGS_FILE

    def tearDown(self):
        self._tmp.cleanup()

    def test_round_trip(self):
        atc.save_settings(self.path, TAUGHT, LIMITS)
        self.assertEqual(atc.load_settings(self.path), (TAUGHT, None))
        self.assertEqual(list(self.dir.iterdir()), [self.path])

    def test_bad_file_falls_back_to_manual(self):
        for content in ("{", "[]", json.dumps({"auto": True})):  # auto, rack untaught
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                settings, problem = atc.load_settings(self.path)
                self.assertFalse(settings.auto)
                self.assertIsNotNone(problem)

    def test_settings_ngc(self):
        path = atc.write_settings_ngc(self.dir, TAUGHT)
        text = path.read_text(encoding="utf-8")
        self.assertIn("#<_atc_auto> = 1", text)
        self.assertIn("#<_atc_pockets> = 12", text)
        self.assertIn("#<_atc_pitch_x> = 40.0000", text)

        # LinuxCNC remembers where the sub starts: it must not move.
        other = atc.settings_ngc_text(replace(TAUGHT, pockets=3, p1_x=-1234.5))
        self.assertEqual(text.index("o<lyemna_atc_settings> sub"),
                         other.index("o<lyemna_atc_settings> sub"))


    def test_pocket_ngc(self):
        tools = [Tool(1, 1), Tool(13, 5), Tool(12, 15), Tool(99, 99)]
        text = atc.write_pocket_ngc(self.dir, tools, 12).read_text(encoding="utf-8")
        self.assertIn("if [#1 EQ 13]\n    o<lyemna_atc_pocket> return [5]", text)
        self.assertNotIn("EQ 12]", text)  # pocket 15: not in the rack
        self.assertNotIn("EQ 99]", text)
        self.assertIn("o<lyemna_atc_pocket> endsub [0]", text)
        self.assertEqual(text.strip().splitlines()[-1], "M2")
        # LinuxCNC remembers where the sub starts: it must not move.
        self.assertEqual(text.index("o<lyemna_atc_pocket> sub"),
                         atc.pocket_ngc_text([], 3).index("o<lyemna_atc_pocket> sub"))


class SensorTest(unittest.TestCase):
    WIRED = {"DRAWBAR_SENSOR_INPUT": "0", "TOOL_SENSOR_INPUT": "1", "SENSOR_TIMEOUT": "2.5"}

    def test_parse(self):
        sensors, problem = atc.parse_sensors(self.WIRED.get)
        self.assertIsNone(problem)
        self.assertEqual(sensors, atc.SpindleSensors(drawbar=0, tool=1, timeout=2.5))
        # No [ATC] section: nothing wired, no problem (the simulator).
        self.assertEqual(atc.parse_sensors(lambda key: None), (atc.NO_SENSORS, None))
        self.assertFalse(atc.NO_SENSORS.any)

    def test_bad_values_give_no_sensors_and_a_problem(self):
        for bad in ({"DRAWBAR_SENSOR_INPUT": "x"}, {"TOOL_SENSOR_INPUT": "64"},
                    {"TOOL_SENSOR_INPUT": "1.5"}, {"SENSOR_TIMEOUT": "0"},
                    {"SENSOR_TIMEOUT": "nan"}, {"TOOL_SENSOR_INPUT": "0"}):
            with self.subTest(bad=bad):
                sensors, problem = atc.parse_sensors({**self.WIRED, **bad}.get)
                self.assertEqual(sensors, atc.NO_SENSORS)
                self.assertIsNotNone(problem)

    def test_written_for_m6_after_the_fixed_header(self):
        sensors = atc.SpindleSensors(drawbar=0, tool=1)
        text = atc.settings_ngc_text(TAUGHT, sensors=sensors)
        self.assertIn("#<_atc_sensor_drawbar> = 0", text)
        self.assertIn("#<_atc_sensor_tool> = 1", text)
        self.assertIn("#<_atc_sensor_timeout> = 2.0000", text)
        self.assertIn("#<_atc_sensor_tool> = -1", atc.settings_ngc_text(TAUGHT))
        self.assertEqual(text.index("o<lyemna_atc_settings> sub"),
                         atc.settings_ngc_text(TAUGHT).index("o<lyemna_atc_settings> sub"))

    def test_fault_messages(self):
        # The case this was written for: a tool in a spindle the controller
        # thinks is empty must say so, not just "stopped".
        text = atc.fault_message({"where": atc.WHERE_START, "sensor": atc.SENSOR_TOOL,
                                  "expect": atc.EXPECT_EMPTY, "tool": 0, "pocket": 0})
        self.assertIn("controller thinks the spindle is empty", text)
        text = atc.fault_message({"where": atc.WHERE_PICK, "sensor": atc.SENSOR_TOOL,
                                  "expect": atc.EXPECT_TOOL, "tool": 5, "pocket": 3})
        self.assertIn("pocket 3", text)
        self.assertIn("T5", text)
        for where in range(1, 7):
            for sensor in (1, 2):
                for expect in (1, 2, 3):
                    with self.subTest(where=where, sensor=sensor, expect=expect):
                        self.assertTrue(atc.fault_message(
                            {"where": where, "sensor": sensor, "expect": expect}))
        self.assertTrue(atc.fault_message({}))


class EventTest(unittest.TestCase):
    def test_parse(self):
        event = atc.parse_event("ATC|op=manual|remove=3.000000|insert=99.000000")
        self.assertEqual((event.op, event.values), ("manual", {"remove": 3, "insert": 99}))

    def test_rejects_others(self):
        for text in ("joint 0 following error", "ATC|", "ATC|op=Manual", "ATC|op=manual|x=a",
                     "ATC|op=manual|remove=1|rm -rf", "ATC|op=m|x=" + "1" * 300, None):
            with self.subTest(text=text):
                self.assertIsNone(atc.parse_event(text))


# -- static checks of the G-code ----------------------------------------------

def _code(text):
    out = []
    for raw in text.splitlines():
        line = re.sub(r"\((?!DEBUG)[^)]*\)", "", raw.split(";", 1)[0]).strip()
        if line:
            out.append(line)
    return out


class RoutineFilesTest(unittest.TestCase):
    def setUp(self):
        self.files = sorted(SUBROUTINES.glob("lyemna_*.ngc"))
        # The generated files (settings, pockets) are tested above.
        self.atc_files = [p for p in self.files if p.stem.startswith(("lyemna_atc", "lyemna_m6"))
                          and p.stem not in (atc.SETTINGS_SUB, atc.POCKET_SUB)]

    def test_named_like_their_files_and_calls_exist(self):
        # Generated at each start, so a fresh copy has no such files yet.
        names = {p.stem for p in self.files} | {atc.SETTINGS_SUB, atc.POCKET_SUB, tls.SETTINGS_SUB}
        self.assertIn("lyemna_m6", names)
        for path in self.atc_files:
            text = path.read_text()
            with self.subTest(file=path.name):
                self.assertEqual(re.findall(r"^\s*o<(\w+)>\s+sub\b", text, re.M), [path.stem])
                self.assertEqual(text.strip().splitlines()[-1], "M2")
                for called in re.findall(r"o<(\w+)>\s+call", text):
                    self.assertIn(called, names)

    def test_blocks_balanced(self):
        for path in self.atc_files:
            stack = []
            for line in _code(path.read_text()):
                with self.subTest(file=path.name, line=line):
                    self.assertEqual(line.count("["), line.count("]"))
                    match = re.match(r"^o(\d+)\s+(if|elseif|else|endif)\b", line, re.I)
                    if match:
                        if match.group(2).lower() == "if":
                            stack.append(match.group(1))
                        else:
                            self.assertTrue(stack and stack[-1] == match.group(1))
                            if match.group(2).lower() == "endif":
                                stack.pop()
            self.assertEqual(stack, [], path.name)

    def test_reads_only_settings_the_ui_writes(self):
        written = {f"_atc_{f.name}" for f in fields(atc.AtcSettings)}
        written |= {f"_atc_sensor_{f.name}" for f in fields(atc.SpindleSensors)}
        for path in self.atc_files:
            for name in re.findall(r"#<(_atc_\w+)>", path.read_text()):
                with self.subTest(file=path.name, name=name):
                    self.assertIn(name, written)

    def test_moves_are_machine_coordinates(self):
        # A work offset must never shift a move over the rack.
        for path in self.atc_files:
            for line in _code(path.read_text()):
                if re.search(r"\bG0?[01]\b", line):
                    with self.subTest(file=path.name, line=line):
                        self.assertRegex(line, r"\bG53\b")

    def test_valves_switch_with_motion(self):
        # M62/M63 (synchronized), never M64/M65 (immediate) in the routines -
        # except the rack and drawbar, see test_rack_switches_before_its_wait.
        for path in self.atc_files:
            if path.stem in ("lyemna_atc_rack", "lyemna_atc_clamp"):
                continue
            with self.subTest(file=path.name):
                self.assertNotRegex(path.read_text(), r"\bM6[45]\b")

    def test_rack_switches_before_its_wait(self):
        # M62/M63 switch with the next move and the G4 after them isn't one,
        # so M26/M23 from MDI never moved the rack, and the drawbar opened
        # as the spindle rose out of the fork. M64/M65 still wait for the
        # move before them (checked on the sim).
        for name in ("lyemna_atc_rack", "lyemna_atc_clamp"):
            with self.subTest(file=name):
                text = "\n".join(_code((SUBROUTINES / f"{name}.ngc").read_text()))
                self.assertRegex(text, r"\bM64\b")
                self.assertRegex(text, r"\bM65\b")
                self.assertNotRegex(text, r"\bM6[23]\b")

    def test_machine_ini_remaps_m6(self):
        # Without the remap the real machine's M6 only records the tool.
        for ini in ("lyemna_machine.ini", "lyemna_sim.ini"):
            if not (ROOT / ini).is_file():
                continue        # the real machine's: not in the public copy
            with self.subTest(ini=ini):
                text = (SUBROUTINES.parent / ini).read_text()
                self.assertRegex(text, r"(?m)^REMAP\s*=\s*M6\s.*\bngc=lyemna_m6\b")

    def test_m26_m23_move_the_rack(self):
        for code, extend in (("m26", "1"), ("m23", "0")):
            with self.subTest(code=code):
                text = "\n".join(_code((SUBROUTINES / f"lyemna_{code}.ngc").read_text()))
                self.assertIn("o<lyemna_atc_settings> call", text)
                self.assertIn(f"o<lyemna_atc_rack> call [{extend}]", text)

    def test_sensors_checked_before_the_risky_move(self):
        # Each check must come before the move it protects: nothing goes
        # near the rack with an unknown spindle, nothing rises with the
        # drawbar still closed in the fork, nothing goes down onto a holder
        # with the drawbar closed, nothing slides out without a clamped tool.
        def order(name, *parts):
            text = "\n".join(_code((SUBROUTINES / f"{name}.ngc").read_text()))
            where = [text.index(part) for part in parts]
            self.assertEqual(where, sorted(where), f"{name}: {parts}")

        order("lyemna_m6", "o<lyemna_atc_check> call [2] [1]", "o<lyemna_atc_rack> call [1]")
        order("lyemna_m6", "o<lyemna_atc_check> call [3] [1]", "o<lyemna_atc_pick> call")
        order("lyemna_atc_drop", "o<lyemna_atc_clamp> call [0]",
              "o<lyemna_atc_check> call [1] [2]", "G53 G0 Z#<_atc_z_safe>\no110",
              "o<lyemna_atc_check> call [3] [3]")
        order("lyemna_atc_pick", "o<lyemna_atc_clamp> call [0]",
              "o<lyemna_atc_check> call [1] [4]", "G53 G1 Z#<_atc_z_engage>",
              "o<lyemna_atc_clamp> call [1]", "o<lyemna_atc_check> call [2] [5]",
              "G53 G1 Y")
        order("lyemna_atc_manual", "M0", "o<lyemna_atc_check> call [2] [6]")

    def test_check_waits_on_the_wired_inputs_only(self):
        text = "\n".join(_code((SUBROUTINES / "lyemna_atc_check.ngc").read_text()))
        self.assertIn("o100 if [#<_atc_sensor_drawbar> GE 0]", text)
        self.assertIn("o110 if [#<_atc_sensor_tool> GE 0 AND #1 NE 1]", text)
        for line in re.findall(r"^M66.*$", text, re.M):
            with self.subTest(line=line):
                self.assertRegex(line, r"L[34] Q#<_atc_sensor_timeout>")
        raw = (SUBROUTINES / "lyemna_atc_check.ngc").read_text()
        # Each failed check tells the UI why, then stops the program.
        self.assertEqual(raw.count("(abort,"), 2)
        self.assertEqual(raw.count("(DEBUG, ATC|op=fault"), 2)

    @unittest.skipUnless((ROOT / "lyemna_machine.ini").is_file(), "needs the real machine's files, not in the public copy")
    def test_machine_hal_interlocks(self):
        # The UI isn't a safety device: these live in realtime HAL.
        hal = (ROOT / "EL7_machine.hal").read_text()
        nets = {}
        for line in hal.splitlines():
            parts = line.split("#", 1)[0].split()
            if parts[:1] == ["net"]:
                nets.setdefault(parts[1], set()).update(p for p in parts[2:] if p not in ("=>", "<="))
        # The spindle runs only through the permit gate.
        self.assertIn("spindle-fwd-and.out", nets["spindle-enable"])
        self.assertIn("lcec.0.6.dout-0", nets["spindle-enable"])
        self.assertIn("spindle-fwd-and.in1", nets["spindle-permit"])
        self.assertIn("spindle-dac-and.in1", nets["spindle-permit"])
        # The drawbar valve opens only with the spindle stopped, from M6 or
        # the button.
        self.assertEqual(nets["valve-out"] & {"or2.0.out", "lcec.0.6.dout-2"},
                         {"or2.0.out", "lcec.0.6.dout-2"})
        self.assertTrue({"unclamp-cmd-and.in1", "unclamp-btn-and.in1"} <= nets["spindle-stopped"])
        for pin in ("motion.digital-out-02", "lcec.0.8.din-0"):
            # Never straight to the valve's OR: always through a gate.
            for members in nets.values():
                if pin in members:
                    self.assertFalse({"or2.0.in0", "or2.0.in1"} & members, pin)
        self.assertIn("motion.feed-inhibit", nets["spindle-drawbar-fault"])
        # Sensor inputs match the ini's [ATC] inputs.
        self.assertIn("motion.digital-in-00", nets["drawbar-released"])
        self.assertIn("motion.digital-in-01", nets["tool-clamped"])
        ini = (ROOT / "lyemna_machine.ini").read_text()
        # -1 = not wired yet (no interface relays): M6 skips that check.
        # Any other number must be the input the HAL nets it to.
        self.assertRegex(ini, r"(?m)^DRAWBAR_SENSOR_INPUT\s*=\s*(0|-1)\s*$")
        self.assertRegex(ini, r"(?m)^TOOL_SENSOR_INPUT\s*=\s*(1|-1)\s*$")
        # Unwired sensors must read "drawbar closed": with INVERT = 1 an
        # unwired input would read open and the spindle permit block it.
        for kind in ("DRAWBAR", "TOOL"):
            if re.search(rf"(?m)^{kind}_SENSOR_INPUT\s*=\s*-1\s*$", ini):
                self.assertRegex(ini, rf"(?m)^{kind}_SENSOR_INVERT\s*=\s*0\s*$")
        self.assertRegex(ini, r"(?m)^POSTGUI_HALFILE\s*=\s*lyemna_atc_postgui\.hal\s*$")
        postgui = (ROOT / "lyemna_atc_postgui.hal").read_text()
        self.assertRegex(postgui, r"(?m)^net spindle-drawbar-fault\s+=>\s+halui\.abort")
        self.assertNotRegex(postgui, r"(?m)^\s*loadrt")

    @unittest.skipUnless((ROOT / "lyemna_machine.ini").is_file(), "needs the real machine's files, not in the public copy")
    def test_postgui_files_agree_on_signal_names(self):
        # A pin sits on one signal only: pendant.hal put
        # halui.program.is-running on pendant-running, and
        # lyemna_atc_postgui.hal on program-running, so halcmd refused the
        # whole file and the Unclamp interlock wasn't wired.
        ini = (ROOT / "lyemna_machine.ini").read_text()
        files = re.findall(r"(?m)^POSTGUI_HALFILE\s*=\s*(\S+)\s*$", ini)
        signals = {}
        for name in files:
            for line in (ROOT / name).read_text().splitlines():
                words = line.split("#", 1)[0].split()
                if len(words) < 3 or words[0] != "net":
                    continue
                for pin in words[2:]:
                    if pin not in ("=>", "<=", "<=>"):
                        signals.setdefault(pin, set()).add((words[1], name))
        for pin, uses in signals.items():
            with self.subTest(pin=pin):
                self.assertEqual(len({sig for sig, _f in uses}), 1, sorted(uses))

    def test_event_messages_match_the_parser(self):
        for path in self.atc_files:
            for message in re.findall(r"\(DEBUG,\s*(ATC\|[^)]*)\)", path.read_text()):
                sample = re.sub(r"#\d+|#<\w+>", "1.000000", message)
                with self.subTest(file=path.name):
                    self.assertIsNotNone(atc.parse_event(sample), message)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the machine setup wizard (run: python -m unittest discover tests):
the profile, motor maths, reading the R1325's ini back, writing
configurations, the 3D shapes, the bus scan, the start configuration and
the wizard's pages."""

import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="lyemna-setup-test-")
os.environ["LYEMNA_STATE_DIR"] = str(Path(_TMP) / "state")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui import hal_graph  # noqa: E402
from cnc_ui.machine_setup import bus_scan, generate, ini_import, scales, shapes, store  # noqa: E402
from cnc_ui.machine_setup import profile as prof  # noqa: E402

MACHINE_INI = ROOT / "lyemna_machine.ini"
SIM_INI = ROOT / "lyemna_sim.ini"


_needs_machine = unittest.skipUnless(MACHINE_INI.is_file(), "needs the real machine's files, not in the public copy")


def _r1325():
    if not MACHINE_INI.is_file():
        raise unittest.SkipTest("needs the real machine's files, not in the public copy")
    return ini_import.import_ini(MACHINE_INI).profile


class ScalesTest(unittest.TestCase):
    def test_counts_per_unit(self):
        self.assertAlmostEqual(scales.counts_per_unit(1600, 1, 1, 5), 320)
        self.assertAlmostEqual(scales.counts_per_unit(1600, 20, 40, 5), 640)
        self.assertAlmostEqual(scales.counts_per_unit(2 ** 24, 1, 1, 10, reverse=True), -1677721.6)
        with self.assertRaises(ValueError):
            scales.counts_per_unit(0, 1, 1, 5)

    def test_helpers(self):
        self.assertEqual(scales.stepper_counts_per_rev(200, 8), 1600)
        self.assertAlmostEqual(scales.rack_pitch(20, 1), 62.8318, places=3)
        self.assertAlmostEqual(scales.motor_rpm(6000, 1, 1, 10), 600)

    def test_split_scale_finds_round_counts(self):
        self.assertEqual(ini_import.split_scale(1677721.6), (16777216.0, 10.0, False))
        # 10 mm pitch first (the most common screw): a guess the wizard shows.
        self.assertEqual(ini_import.split_scale(-320.0), (3200.0, 10.0, True))
        counts, pitch, _rev = ini_import.split_scale(123.4567)
        self.assertEqual(pitch, 1.0)
        self.assertAlmostEqual(counts, 123.4567)


class ProfileTest(unittest.TestCase):
    def test_every_type_has_clean_defaults(self):
        for key, spec in prof.TYPES.items():
            p = prof.clean(prof.defaults(key))
            self.assertEqual(p["type"], key)
            self.assertEqual("".join(a["letter"] for a in p["axes"]), spec["axes"])
            self.assertEqual([lvl for lvl, _t in prof.problems(p) if lvl == "error"], [], key)

    def test_gantry_joints(self):
        p = prof.clean(prof.defaults("router_moving_gantry"))
        self.assertEqual(prof.coordinates(p), "XYYZ")
        self.assertEqual(prof.kinematics(p), "trivkins coordinates=XYYZ kinstype=BOTH")
        self.assertEqual([prof.joint_name(a, k) for _j, a, k in prof.joints(p)], ["X", "Y1", "Y2", "Z"])
        lathe = prof.clean(prof.defaults("lathe"))
        self.assertEqual(prof.kinematics(lathe), "trivkins coordinates=XZ")

    def test_clean_refuses_bad_values(self):
        bad = [
            lambda p: p["axes"][0].update(min=5, max=1),
            lambda p: p["axes"][0]["motors"][0].update(counts_per_rev=0),
            lambda p: p["axes"][0]["motors"][0]["home_input"].update(pin="lcec.0.5.din-0; rm -rf"),
            lambda p: p["axes"][0]["home"].update(final_position=99999),
            lambda p: p.update(type="spaceship"),
            lambda p: p.update(name="a\nb"),
            lambda p: p["axes"][0].update(max_velocity=float("nan")),
            lambda p: p["connection"].update(kind="modbus"),
            lambda p: p["connection"]["terminals"].append({"slave": 1, "type": "EL1008<x>"}),
        ]
        for n, change in enumerate(bad):
            p = prof.defaults()
            change(p)
            with self.assertRaises(prof.ProfileError, msg=str(n)):
                prof.clean(p)

    def test_real_machine_needs_estop_and_drives(self):
        p = _r1325()
        p["safety"]["estop_input"]["pin"] = ""
        errors = [t for lvl, t in prof.problems(prof.clean(p)) if lvl == "error"]
        self.assertTrue(any("E-stop" in t for t in errors))
        p = _r1325()
        p["axes"][0]["motors"][0]["output"] = 40
        self.assertTrue(any("bus position 40" in t for lvl, t in prof.problems(prof.clean(p))))

    def test_gantry_squaring_needs_both_switches(self):
        p = _r1325()
        prof.axis(p, "Y")["motors"][1]["home_input"]["pin"] = ""
        self.assertTrue(any("squaring" in t for lvl, t in prof.problems(prof.clean(p)) if lvl == "error"))

    def test_outputs_once_and_inputs_one_way(self):
        p = _r1325()
        p["coolant"]["mist_output"] = p["safety"]["z_brake_output"]
        self.assertTrue(any("same output" in t for _l, t in prof.problems(prof.clean(p))))
        p = _r1325()
        p["probe"]["tls_input"] = {"pin": p["probe"]["probe_input"]["pin"], "invert": False}
        self.assertTrue(any("opposite" in t for _l, t in prof.problems(prof.clean(p))))

    def test_pin_lists_from_terminals(self):
        p = _r1325()
        self.assertIn("lcec.0.5.din-0", prof.inputs(p))
        self.assertIn("lcec.0.8.din-7", prof.inputs(p))
        self.assertIn("lcec.0.6.dout-5", prof.outputs(p))
        self.assertEqual(prof.analog_outputs(p), ["lcec.0.7.aout-0-value", "lcec.0.7.aout-1-value"])
        self.assertEqual(prof.inputs(prof.defaults()), [])


@_needs_machine
class ImportTest(unittest.TestCase):
    """The R1325 (lyemna_machine.ini + EL7_machine.hal + ethercat-conf.xml)
    is the first example: everything the wizard asks is read back."""

    @classmethod
    def setUpClass(cls):
        cls.result = ini_import.import_ini(MACHINE_INI)
        cls.p = cls.result.profile

    def test_machine(self):
        p = self.p
        self.assertEqual(p["name"], "Lyemna R1325")
        self.assertEqual(p["type"], "router_moving_gantry")
        self.assertEqual(prof.coordinates(p), "XYYZ")
        self.assertEqual(self.result.notes, [])

    def test_axes_and_homing(self):
        x, y, z = (prof.axis(self.p, c) for c in "XYZ")
        self.assertEqual((x["min"], x["max"], y["min"], y["max"], z["min"], z["max"]), (0, 510, -840, 0, -210, 25))
        self.assertEqual(x["home"], {"switch_position": -5.0, "final_position": 0.0, "search_velocity": -8.0,
                                     "latch_velocity": -5.0, "sequence": 1})
        self.assertEqual((y["home"]["sequence"], y["home"]["switch_position"], y["home"]["final_position"]),
                         (-2, 5.0, -10.0))
        self.assertEqual(z["home"]["switch_position"], 30.0)

    def test_motors(self):
        x, y, z = (prof.axis(self.p, c) for c in "XYZ")
        self.assertEqual([m["output"] for a in (x, y, z) for m in a["motors"]], [0, 1, 2, 3])
        self.assertAlmostEqual(prof.scale(x["motors"][0]), 1677721.6)
        self.assertAlmostEqual(prof.scale(y["motors"][1]), -1677721.6)
        self.assertEqual([m["reverse"] for m in y["motors"]], [True, True])

    def test_switches(self):
        x, y, z = (prof.axis(self.p, c) for c in "XYZ")
        self.assertEqual(x["motors"][0]["home_input"], {"pin": "lcec.0.5.din-0", "invert": True})
        self.assertEqual([m["home_input"]["pin"] for m in y["motors"]], ["lcec.0.5.din-2", "lcec.0.5.din-5"])
        self.assertEqual(x["motors"][0]["limit"], "home_limit")
        zm = z["motors"][0]
        self.assertEqual((zm["home_input"]["pin"], zm["limit"]), ("lcec.0.5.din-4", "home"))
        self.assertEqual((zm["limit_input"], zm["limit_side"]), ({"pin": "lcec.0.5.din-3", "invert": True}, "min"))

    def test_bus(self):
        conn = self.p["connection"]
        self.assertEqual(conn["kind"], "ethercat")
        self.assertEqual(conn["cycle_ns"], 1000000)
        self.assertEqual([d["slave"] for d in conn["drives"]], [0, 1, 2, 3])
        self.assertEqual({(d["vid"], d["pid"]) for d in conn["drives"]}, {("0x00004321", "0x000010da")})
        self.assertEqual([t["type"] for t in conn["terminals"]], ["EK1100", "EL1008", "EL2008", "EL4002", "EL1008"])

    def test_spindle_probe_safety(self):
        p = self.p
        self.assertEqual(p["spindle"]["kind"], "analog")
        self.assertEqual(p["spindle"]["max_rpm"], 24000)
        self.assertEqual((p["spindle"]["on_output"], p["spindle"]["speed_output"]),
                         ("lcec.0.6.dout-0", "lcec.0.7.aout-0-value"))
        self.assertEqual(p["probe"]["probe_input"], {"pin": "lcec.0.5.din-7", "invert": True})
        self.assertEqual(p["probe"]["tls_input"], {"pin": "lcec.0.5.din-1", "invert": True})
        self.assertEqual(p["safety"], {"estop_input": {"pin": "lcec.0.5.din-6", "invert": False}, "bus_check": True,
                                       "z_brake_output": "lcec.0.6.dout-5"})
        self.assertEqual(p["coolant"]["mist_output"], "lcec.0.6.dout-1")

    def test_simulator(self):
        result = ini_import.import_ini(SIM_INI)
        self.assertEqual(result.profile["connection"]["kind"], "sim")
        self.assertEqual(prof.coordinates(result.profile), "XYZ")
        self.assertFalse(any("no scale" in n for n in result.notes))

    def test_unreadable(self):
        with self.assertRaises(ini_import.ImportError_):
            ini_import.import_ini(Path(_TMP) / "missing.ini")
        bad = Path(_TMP) / "noaxes.ini"
        bad.write_text("[EMC]\nMACHINE = x\n")
        with self.assertRaises(ini_import.ImportError_):
            ini_import.import_ini(bad)


class GenerateTest(unittest.TestCase):
    def test_simulator_files(self):
        for key in prof.TYPES:
            texts = generate.files(prof.defaults(key, f"Test {key}"), ROOT)
            stem = generate.slug(f"Test {key}")
            self.assertEqual(set(texts), {f"{stem}.ini", generate.PROFILE_FILE})
            ini = texts[f"{stem}.ini"]
            self.assertIn("HALFILE = LIB:basic_sim.tcl", ini)
            self.assertIn(f"SUBROUTINE_PATH = subroutines:{ROOT}/subroutines", ini)
            self.assertEqual("LATHE = 1" in ini, key == "lathe")

    def test_refuses(self):
        p = prof.defaults()
        p["connection"]["kind"] = "parport"
        with self.assertRaises(generate.GenerateError):
            generate.files(p, ROOT)
        p = _r1325()
        p["safety"]["estop_input"]["pin"] = ""
        with self.assertRaises(generate.GenerateError):
            generate.files(p, ROOT)
        with self.assertRaises(generate.GenerateError):
            generate.files(_r1325(), "/a path/with spaces")

    def test_ethercat_hal_safety(self):
        texts = generate.files(_r1325(), ROOT)
        hal = texts["lyemna_r1325.hal"]
        self.assertIn("net estop-enable estop-and.out => iocontrol.0.emc-enable-in", hal)
        self.assertIn("net ethercat-all-op lcec.0.all-op => estop-hw-and.in1", hal)
        self.assertNotIn("user-enable-out => iocontrol.0.emc-enable-in", hal)   # never a loop-back
        for j in range(4):
            self.assertIn(f"cia402.{j}.drv-fault => joint.{j}.amp-fault-in", hal)
        xml = texts["ethercat-conf.xml"]
        self.assertEqual(xml.count('type="generic"'), 4)
        self.assertIn('<slave idx="7" type="EL4002"/>', xml)

    def test_every_pin_on_one_signal(self):
        hal = generate.files(_r1325(), ROOT)["lyemna_r1325.hal"]
        seen = {}
        for st in hal_graph.statements(hal.splitlines()):
            if st.words[0] == "net":
                for word in st.words[2:]:
                    if word not in ("=>", "<="):
                        self.assertEqual(seen.setdefault(word, st.words[1]), st.words[1], word)

    def test_round_trip(self):
        """Written, then read back: the same machine."""
        original = prof.clean(_r1325())
        base = Path(tempfile.mkdtemp(dir=_TMP))
        ini = store.write(original, base)
        self.assertTrue((ini.parent / "subroutines").is_dir())
        self.assertTrue((ini.parent / "tool.tbl").is_file())
        back = ini_import.import_ini(ini).profile
        self.assertEqual(back, original)

    def test_round_trip_without_saved_profile(self):
        """The ini and HAL alone say it all (a hand edit after the wizard)."""
        original = prof.clean(_r1325())
        base = Path(tempfile.mkdtemp(dir=_TMP))
        ini = store.write(original, base)
        (ini.parent / generate.PROFILE_FILE).unlink()
        back = ini_import.import_ini(ini).profile
        self.assertEqual(back["axes"], original["axes"])
        for key in ("spindle", "probe", "safety", "coolant", "connection"):
            self.assertEqual(back[key], original[key], key)

    def test_rewrite_keeps_backup(self):
        base = Path(tempfile.mkdtemp(dir=_TMP))
        p = prof.defaults("mill", "Bench mill")
        ini = store.write(p, base)
        self.assertEqual(store.existing(p, base), ini)
        p["axes"][0]["max"] = 400.0
        store.write(p, base)
        self.assertTrue(ini.with_name(ini.name + ".bak").is_file())
        self.assertIn("MAX_LIMIT = 400", ini.read_text())


class ShapesTest(unittest.TestCase):
    def test_every_type(self):
        for key in prof.TYPES:
            p = prof.clean(prof.defaults(key))
            parts = shapes.parts(p)
            motors = [x for x in parts if x.role == "motor"]
            self.assertEqual(len(motors), len(prof.joints(p)), key)
            self.assertEqual(sum(x.role == "tool" for x in parts), 1, key)
            lo_x, hi_x, *_rest = shapes.bounds(parts)
            self.assertLess(lo_x, hi_x)

    def test_gantry_moves_with_y(self):
        parts = shapes.parts(prof.clean(prof.defaults("router_moving_gantry")))
        beam = next(x for x in parts if x.name == "beam")
        self.assertEqual(shapes.offset(beam, {"X": 10, "Y": -100, "Z": -5}), (0.0, -100.0, 0.0))
        table = next(x for x in shapes.parts(prof.clean(prof.defaults("router_fixed_gantry"))) if x.name == "table")
        self.assertEqual(shapes.offset(table, {"Y": -100}), (0.0, 100.0, 0.0))


class BusScanTest(unittest.TestCase):
    SAMPLE = """=== Master 0, Slave 0 ===
Device: Main
State: PREOP
Identity:
  Vendor Id:       0x00004321
  Product code:    0x000010da
Device name: EL7-EC Servo
=== Master 0, Slave 1 ===
Identity:
  Vendor Id:       0x00000002
  Product code:    0x044c2c52
Device name: EK1100 EtherCAT-Koppler (2A E-Bus)
=== Master 0, Slave 2 ===
Identity:
  Vendor Id:       0x00000002
  Product code:    0x03f03052
Device name: EL1008 8K. Dig. Eingang 24V, 3ms
"""

    def test_parse(self):
        drives, terminals = bus_scan.parse(self.SAMPLE)
        self.assertEqual(drives, [{"slave": 0, "vid": "0x00004321", "pid": "0x000010da", "name": "EL7-EC Servo"}])
        self.assertEqual(terminals, [{"slave": 1, "type": "EK1100"}, {"slave": 2, "type": "EL1008"}])
        self.assertEqual(bus_scan.parse("garbage\n=== Master 1, Slave 0 ===\n"), ([], []))


class StoreTest(unittest.TestCase):
    def setUp(self):
        for name in (store.STATE_FILE, store.SWITCH_FILE):
            (Path(os.environ["LYEMNA_STATE_DIR"]) / name).unlink(missing_ok=True)

    @_needs_machine
    def test_start_ini(self):
        self.assertIsNone(store.start_ini())
        self.assertFalse(store.chosen())
        store.set_start_ini(MACHINE_INI)
        self.assertEqual(store.start_ini(), MACHINE_INI.resolve())
        self.assertTrue(store.chosen())
        store.set_start_ini(None)
        self.assertIsNone(store.start_ini())
        self.assertTrue(store.chosen())

    def test_switch_once(self):
        self.assertIsNone(store.take_switch())
        store.request_switch(SIM_INI)
        self.assertEqual(store.take_switch(), SIM_INI.resolve())
        self.assertIsNone(store.take_switch())

    @_needs_machine
    def test_main_uses_start_ini(self):
        import main  # noqa: PLC0415

        store.set_start_ini(MACHINE_INI)
        try:
            self.assertEqual(main._standalone_ini_from_argv(["main.py"]), MACHINE_INI.resolve())
            self.assertEqual(main._standalone_ini_from_argv(["main.py", str(SIM_INI)]), SIM_INI.resolve())
        finally:
            store.set_start_ini(None)
        self.assertEqual(main._standalone_ini_from_argv(["main.py"]), main._DEFAULT_INI)


class WizardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415

        cls.app = QApplication.instance() or QApplication([])

    def test_every_step_builds(self):
        from cnc_ui.widgets.setup_wizard import STEPS, SetupWizard  # noqa: PLC0415

        for p in (None, _r1325()):
            w = SetupWizard(None, p, preview=False)
            for n in range(len(STEPS)):
                w.go(n)
                self.assertEqual(w.step_key(), STEPS[n][0])
            w.preview.shutdown()

    def test_type_gantry_and_connection(self):
        from cnc_ui.widgets.setup_wizard import SetupWizard  # noqa: PLC0415

        w = SetupWizard(None, preview=False)
        w._set_type("mill")
        self.assertEqual(prof.coordinates(w.data), "XYZ")
        w._set_type("router_fixed_gantry")
        w._set_gantry(prof.axis(w.data, "Y"), True)
        self.assertEqual(prof.coordinates(w.data), "XYYZ")
        self.assertLess(prof.axis(w.data, "Y")["home"]["sequence"], 0)
        w._set_connection("ethercat")
        conn = w.data["connection"]
        self.assertEqual([d["slave"] for d in conn["drives"]], [0, 1, 2, 3])
        self.assertEqual([t["slave"] for t in conn["terminals"]], [4, 5, 6, 7])
        w._set_gantry(prof.axis(w.data, "Y"), False)
        self.assertEqual([d["slave"] for d in conn["drives"]], [0, 1, 2])
        w.preview.shutdown()

    @_needs_machine
    def test_settings_page(self):
        from cnc_ui.widgets.machine_settings_page import MachineSettingsPage, MachineSetupFlow  # noqa: PLC0415

        page = MachineSettingsPage()
        page.bind(MachineSetupFlow(page, MACHINE_INI, lambda: False, lambda ini: None))
        page.refresh()
        texts = [w.text() for w in page.findChildren(type(page.buttons["edit"]).__mro__[0])]
        self.assertIn("Edit in the wizard", texts)
        from PySide6.QtWidgets import QLabel  # noqa: PLC0415

        labels = " ".join(label.text() for label in page.findChildren(QLabel))
        self.assertIn("Lyemna R1325", labels)
        self.assertIn("lcec.0.5.din-6", labels)

    def test_welcome(self):
        from cnc_ui.widgets.welcome_dialog import WelcomeDialog  # noqa: PLC0415

        self.assertNotIn("keep", WelcomeDialog(None).buttons)
        dialog = WelcomeDialog(None, "lyemna_machine.ini")
        dialog.buttons["keep"].click()
        self.assertEqual(dialog.choice, "keep")

    def test_preview_dimensions(self):
        """The 3D view's dimension lines: one per travel, the axis' length,
        standing outside every part; a lathe's two axes."""
        from cnc_ui.widgets import machine_preview as mp  # noqa: PLC0415

        p = prof.clean(prof.defaults("router_moving_gantry"))
        part_list = shapes.parts(p)
        dims = mp.dimensions(p, part_list)
        self.assertEqual([d[0] for d in dims], ["X", "Y", "Z"])
        for letter, length, segs, at, gap, arrows, ends in dims:
            axis = prof.axis(p, letter)
            self.assertAlmostEqual(length, axis["max"] - axis["min"])
            self.assertGreater(gap, 0)
            (a, b) = segs[0]
            self.assertAlmostEqual(math.dist(a, b), length)
            # The value in the middle of the line, an arrowhead at each end.
            self.assertAlmostEqual(math.dist(at, a), length / 2)
            self.assertEqual(sorted(tuple(h[0]) for h in arrows), sorted([tuple(a), tuple(b)]))
            # - past the lowest end, + past the highest.
            (minus, m_at), (plus, p_at) = ends
            self.assertEqual((minus, plus), (f"-{letter}", f"+{letter}"))
            self.assertLess(math.dist(m_at, a), math.dist(m_at, b))
            self.assertLess(math.dist(p_at, b), math.dist(p_at, a))
        lo_x, hi_x, lo_y = shapes.bounds(part_list)[:3]
        self.assertLess(dims[0][2][0][0][1], lo_y)          # X in front of the machine
        self.assertGreater(dims[1][2][0][0][0], hi_x)       # Y right of it
        self.assertLess(dims[2][2][0][0][0], lo_x)          # Z left of it
        # Home: each axis at its final position, on the travel box.
        travel = next(t for t in part_list if t.role == "travel")
        home = mp.home_point(p, part_list)
        for letter, i in (("X", 0), ("Y", 1), ("Z", 2)):
            axis = prof.axis(p, letter)
            self.assertAlmostEqual(home[i] - travel.center[i],
                                   axis["home"]["final_position"] - (axis["min"] + axis["max"]) / 2)
        lathe = prof.clean(prof.defaults("lathe"))
        self.assertEqual([d[0] for d in mp.dimensions(lathe, shapes.parts(lathe))], ["Z", "X"])
        self.assertEqual(mp.length_text("X", 1300.0, "mm"), "X 1300 mm")
        self.assertEqual(mp.length_text("Y", 51.2, "inch"), "Y 51.2 in")

    def test_preview_no_pan(self):
        """The wizard's view orbits and zooms only, and nothing in it is
        see-through."""
        from cnc_ui.widgets import machine_preview  # noqa: PLC0415

        self.assertEqual(machine_preview.view_buttons({"left": "orbit", "middle": "pan", "right": "zoom"}),
                         {"left": "orbit", "middle": "orbit", "right": "zoom"})
        source = Path(machine_preview.__file__).read_text(encoding="utf-8")
        self.assertNotIn("SetOpacity(0", source)


if __name__ == "__main__":
    unittest.main()

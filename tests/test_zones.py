# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the zones (run: python -m unittest discover tests)."""

import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication, QObject, Signal  # noqa: E402

from cnc_ui import atc, tls, zones  # noqa: E402
from cnc_ui.zone_guard import ZoneGuard  # noqa: E402

LIMITS = {"X": (0.0, 480.0), "Y": (-400.0, 0.0), "Z": (-150.0, 0.0)}
VISE = zones.Zone("Vise", "vise", 200.0, 420.0, -270.0, -150.0, z_top=-80.0)
RACK = zones.Zone("Rack", "atc", 0.0, 40.0, -380.0, -60.0)  # full height


def settings(*items, clearance=5.0):
    return zones.ZoneSettings(zones=items, clearance=clearance).validated(LIMITS)


class ValidationTest(unittest.TestCase):
    def test_good_zones(self):
        settings(VISE, RACK)

    def test_bad_values(self):
        for bad in (
            replace(VISE, x_max=VISE.x_min),             # no width
            replace(VISE, name=""),
            replace(VISE, name="x" * 40),
            replace(VISE, name="Vise; rm -rf"),
            replace(VISE, kind="laser"),
            replace(VISE, z_top=float("nan")),
            replace(VISE, model="../../etc/passwd"),
            replace(VISE, enabled="yes"),
            replace(VISE, footprint_only=1),
            replace(VISE, visible="no"),
        ):
            with self.assertRaises(ValueError):
                bad.validated()

    def test_settings_rules(self):
        with self.assertRaises(ValueError):
            settings(VISE, replace(RACK, name="vise"))   # names differ by case only
        with self.assertRaises(ValueError):
            settings(replace(VISE, x_min=600.0, x_max=700.0))  # outside the travel
        with self.assertRaises(ValueError):
            settings(VISE, clearance=-1.0)

    def test_new_zone_names_and_defaults(self):
        s = settings(VISE)
        zone = zones.new_zone(s, "vise", limits=LIMITS)
        self.assertEqual(zone.name, "Vise 2")
        self.assertAlmostEqual(zone.width, zones.KINDS["vise"][1][0])
        drawn = zones.new_zone(s, "clamp", 10, 20, 50, 5)   # corners in any order
        self.assertEqual((drawn.x_min, drawn.x_max, drawn.y_min, drawn.y_max), (10, 50, 5, 20))


class PathTest(unittest.TestCase):
    def test_passing_over_a_low_zone_is_fine(self):
        hits, segments = zones.path_hits([(0, -200, 0), (480, -200, 0)], settings(VISE))
        self.assertEqual((hits, segments), ([], set()))

    def test_plunge_into_the_vise(self):
        path = [(0, -200, 0), (300, -200, 0), (300, -200, -100)]
        hits, segments = zones.path_hits(path, settings(VISE))
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].zone, "Vise")
        self.assertEqual(hits[0].segment, 1)
        self.assertAlmostEqual(hits[0].point[2], -75.0)   # top -80 + 5 clearance
        self.assertEqual(segments, {1})

    def test_full_height_zone_blocks_any_z(self):
        hits, _ = zones.path_hits([(100, -200, 0), (20, -200, 0)], settings(RACK))
        self.assertEqual(hits[0].zone, "Rack")

    def test_disabled_zone_and_tool_radius(self):
        path = [(100, -200, -100), (192, -200, -100)]   # stops 8 mm before the vise
        self.assertEqual(zones.path_hits(path, settings(VISE))[0], [])
        self.assertTrue(zones.path_hits(path, settings(VISE), tool_radius=4.0)[0])
        off = replace(VISE, enabled=False)
        self.assertEqual(zones.path_hits(path, settings(off), tool_radius=4.0)[0], [])


class JogTest(unittest.TestCase):
    def test_shortened_at_the_edge(self):
        allowed, zone = zones.jog_limit(settings(VISE), (100, -200, -90), 0, 200.0)
        self.assertAlmostEqual(allowed, 95.0)
        self.assertEqual(zone.name, "Vise")

    def test_z_down_onto_the_vise(self):
        allowed, zone = zones.jog_limit(settings(VISE), (300, -200, -50), 2, -100.0)
        self.assertAlmostEqual(allowed, -25.0)

    def test_clear_move(self):
        self.assertEqual(zones.jog_limit(settings(VISE), (100, -200, 0), 0, 300.0), (300.0, None))

    def test_inside_may_only_leave(self):
        s = settings(VISE)
        self.assertEqual(zones.jog_limit(s, (300, -200, -90), 2, -5.0)[0], 0.0)
        self.assertEqual(zones.jog_limit(s, (300, -200, -90), 2, 10.0), (10.0, None))


class FileTest(unittest.TestCase):
    def test_round_trip_and_bad_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / zones.SETTINGS_FILE
            flat = replace(RACK, footprint_only=True, visible=False)
            zones.save_settings(path, settings(VISE, flat, clearance=3.0), LIMITS)
            loaded, problem = zones.load_settings(path)
            self.assertIsNone(problem)
            self.assertEqual(loaded, settings(VISE, flat, clearance=3.0))
            path.write_text('{"zones": [{"name": "X", "x_min": "a"}]}')
            loaded, problem = zones.load_settings(path)
            self.assertEqual(loaded.zones, ())
            self.assertIn("no zones are protected", problem)

    def test_model_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            binary = tmp / "vise.stl"
            binary.write_bytes(b"solid but binary".ljust(80, b" ") + (1).to_bytes(4, "little") + bytes(50))
            ascii_stl = tmp / "clamp.stl"
            ascii_stl.write_text("solid clamp\nendsolid clamp\n")
            junk = tmp / "junk.stl"
            junk.write_bytes(b"\x00" * 200)
            zones.check_model_file(binary)
            zones.check_model_file(ascii_stl)
            with self.assertRaises(ValueError):
                zones.check_model_file(junk)
            with self.assertRaises(ValueError):
                zones.check_model_file(tmp / "x.obj")
            name = zones.import_model(binary, tmp / zones.MODELS_DIR)
            self.assertEqual(name, "vise.stl")
            self.assertTrue((tmp / zones.MODELS_DIR / "vise.stl").is_file())


class StepModelTest(unittest.TestCase):
    FIXTURE = Path(__file__).resolve().parent / "fixtures" / "nccam" / "bracket.step"

    def test_convert_to_stl(self):
        with tempfile.TemporaryDirectory() as tmp:
            name, warnings = zones.convert_step_model(self.FIXTURE, tmp)
            self.assertEqual(warnings, [])
            self.assertEqual(name, "bracket.step.stl")
            path = zones.check_model_file(Path(tmp) / name)   # a valid binary STL
            triangles = int.from_bytes(path.read_bytes()[80:84], "little")
            self.assertGreater(triangles, 0)

    def test_bad_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            junk = Path(tmp) / "junk.step"
            junk.write_text("not a step file")
            with self.assertRaises(ValueError):
                zones.convert_step_model(junk, tmp)
            with self.assertRaises(ValueError):
                zones.convert_step_model(Path(tmp) / "x.stl", tmp)

    def test_names(self):
        self.assertEqual(zones.step_model_name("/a/My vise; v2*.STEP"), "My vise_ v2_.step.stl")
        self.assertEqual(zones.step_model_name("/a/;;;.stp"), "___.step.stl")
        replace(VISE, model=zones.step_model_name("/a/vise.step")).validated()


class FitTest(unittest.TestCase):
    def test_fit_atc_and_tls(self):
        rack = atc.AtcSettings(pockets=4, p1_x=20.0, p1_y=-100.0, pitch_y=-60.0, slide_y=30.0)
        zone = zones.fit_atc(RACK, rack)
        m = zones.FIT_MARGIN["atc"]
        self.assertEqual((zone.x_min, zone.x_max), (20.0 - m, 20.0 + m))
        self.assertEqual((zone.y_min, zone.y_max), (-280.0 - m, -70.0 + m))
        sensor = replace(tls.TlsSettings(), sensor_x=450.0, sensor_y=-20.0)
        zone = zones.fit_tls(replace(RACK, kind="tls"), sensor)
        self.assertEqual((zone.x_min, zone.x_max), (450.0 - 25.0, 450.0 + 25.0))


class _FakeBridge(QObject):
    machinePositionChanged = Signal(float, float, float)
    toolChanged = Signal(int, float, float)
    coordinatesChanged = Signal(tuple, tuple, tuple, tuple)

    def __init__(self):
        super().__init__()
        self.calls = []
        self.mdi_check = None
        self.modal = (False, False, 0)

    def set_mdi_check(self, check, lines_check=None):
        self.mdi_check = check
        self.mdi_lines_check = lines_check

    def modal_state(self):
        return self.modal

    def jog_start(self, axis, direction, velocity):
        self.calls.append(("start", axis, direction))

    def jog_stop(self, axis):
        self.calls.append(("stop", axis))

    def jog_increment(self, axis, direction, distance, velocity):
        self.calls.append(("step", axis, direction, round(distance, 3)))


class _Store:
    def __init__(self, s):
        self.settings = s


class GuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.bridge = _FakeBridge()
        self.guard = ZoneGuard(self.bridge, _Store(settings(VISE)))
        self.blocked = []
        self.guard.blocked.connect(self.blocked.append)

    def test_step_shortened_and_refused(self):
        self.bridge.machinePositionChanged.emit(100.0, -200.0, -90.0)
        self.guard.jog("X", 1, 100.0, 20.0)
        self.assertEqual(self.bridge.calls[-1], ("step", "X", 1, 95.0))
        self.bridge.machinePositionChanged.emit(195.0, -200.0, -90.0)
        self.assertFalse(self.guard.jog("X", 1, 10.0, 20.0))
        self.assertEqual(len(self.blocked), 2)

    def test_tool_length_counts(self):
        # Spindle at Z -40 with a 45 mm tool: the tip is at -85, in the vise
        # height, so an X jog into it is limited.
        self.bridge.toolChanged.emit(1, 0.0, 45.0)
        self.bridge.machinePositionChanged.emit(100.0, -200.0, -40.0)
        self.guard.jog("X", 1, 200.0, 20.0)
        self.assertEqual(self.bridge.calls[-1], ("step", "X", 1, 95.0))

    def test_mdi_check_through_the_bridge(self):
        self.bridge.machinePositionChanged.emit(300.0, -50.0, -90.0)
        self.assertIn("Vise zone", self.bridge.mdi_check("G0 Y-200"))
        self.assertIsNone(self.bridge.mdi_check("G0 Y-100"))
        # Incremental mode reported by the interpreter.
        self.bridge.modal = (True, False, 0)
        self.assertIn("Vise zone", self.bridge.mdi_check("G0 Y-150"))

    def test_mdi_lines_checked_from_each_end(self):
        # Lift, travel over the vise, then go down into it: only the last
        # line enters it, and only from where the travel ends.
        self.bridge.machinePositionChanged.emit(300.0, -50.0, -90.0)
        lines = ["G90 G53 G0 Z0", "G90 G0 X300 Y-200", "G90 G0 Z-90"]
        self.assertIsNone(self.bridge.mdi_check(lines[2]))
        self.assertIn("Vise zone", self.bridge.mdi_lines_check(lines))
        self.assertIsNone(self.bridge.mdi_lines_check(lines[:2]))
        # A stored position (G30) can't be followed: let through.
        self.assertIsNone(self.bridge.mdi_lines_check(["G90 G53 G0 Z#5183", "G90 G30"]))

    def test_continuous_stops_before_the_zone(self):
        self.bridge.machinePositionChanged.emit(100.0, -200.0, -90.0)
        self.assertTrue(self.guard.jog("X", 1, None, 50.0))     # 50 mm/s, looks 15 mm ahead
        self.bridge.machinePositionChanged.emit(170.0, -200.0, -90.0)
        self.assertEqual(self.bridge.calls[-1], ("start", "X", 1))
        self.bridge.machinePositionChanged.emit(185.0, -200.0, -90.0)
        self.assertEqual(self.bridge.calls[-1], ("stop", "X"))
        self.guard.release("X")                                 # already stopped: no second stop
        self.assertEqual(self.bridge.calls.count(("stop", "X")), 1)


class MdiTest(unittest.TestCase):
    START = (300.0, -50.0, -20.0)

    def hit(self, line, state=zones.MdiState(), start=START, s=None):
        return zones.mdi_hit(line, start, s or settings(replace(VISE, z_top=None)), state)

    def test_straight_moves(self):
        self.assertEqual(self.hit("G0 Y-200")[0], "Vise")
        self.assertEqual(self.hit("g0y-200")[0], "Vise")              # lower case, no spaces
        self.assertIsNone(self.hit("G0 Y-100"))
        self.assertEqual(self.hit("G91 G0 Y-150")[0], "Vise")
        self.assertEqual(self.hit("G0 Y-8 G20")[0], "Vise")           # inches
        self.assertEqual(self.hit("Y-200", zones.MdiState(motion=1))[0], "Vise")  # modal G1

    def test_work_offset_and_g53(self):
        # G54 zero at Y -100: "Y-100" is machine Y -200, inside the vise.
        state = zones.MdiState(offset=(0.0, -100.0, 0.0))
        self.assertEqual(self.hit("G0 Y-100", state)[0], "Vise")
        self.assertIsNone(self.hit("G53 G0 Y-100", state))

    def test_low_zone_and_height(self):
        s = settings(VISE)                                            # top Z -80
        self.assertIsNone(self.hit("G0 Y-200", s=s))                  # passes over at Z -20
        self.assertEqual(self.hit("G0 Y-200 Z-100", s=s)[0], "Vise")

    def test_arcs(self):
        # Half circle from (300, -50) round (300, -150): its far side,
        # (400, -150), is inside the vise; the straight line from start to
        # end (X 300) would not be.
        self.assertEqual(self.hit("G2 X300 Y-250 I0 J-100", s=settings(
            replace(VISE, x_min=350.0, z_top=None)))[0], "Vise")
        self.assertIsNone(self.hit("G2 X300 Y-50 I0 J-150"))          # full circle around it

    def test_lines_that_move_nothing(self):
        for line in ("M3 S1000", "o<lyemna_tls> call [0]", "G54", "T2 M6 G43", "G28", "(G0 Y-200)",
                     "G0 Y#<_y>"):
            self.assertIsNone(self.hit(line), line)

    def test_leaving_a_zone(self):
        inside = (300.0, -200.0, -20.0)
        self.assertIsNone(self.hit("G0 Y-50", start=inside))
        self.assertEqual(self.hit("G0 X350", start=inside)[0], "Vise")



def _open_vise(opening=60.0, **extra):
    """A 5" vise lying along X (x 100..494, y -202.5..-77.5: as wide as
    its jaws), its jaws' top at Z -80 (floor -120), opened by `opening`."""
    base = zones.Zone("Vise", "vise", 100.0, 101.0, -230.0, -229.0, z_top=-80.0)
    sized = zones.vise_sized(replace(base, x_max=500.0, y_max=-50.0), "5in")
    return replace(sized, x_min=100.0, x_max=494.0, y_min=-202.5, y_max=-77.5,
                   vise_opening=opening, **extra).validated()


class ViseOpeningTest(unittest.TestCase):
    def test_standard_size_and_layout(self):
        vise = _open_vise()
        self.assertEqual((vise.width, vise.depth), (394.0, 125.0))
        self.assertEqual((zones.vise_jaw_width(vise), vise.vise_jaw_height, vise.vise_height),
                         (125.0, 40.0, 114.0))
        layout = zones.vise_layout(vise)
        self.assertTrue(layout.along_x)
        self.assertAlmostEqual(layout.opening, 60.0)
        self.assertAlmostEqual(layout.floor, -120.0)
        x0, x1, y0, y1 = layout.opening_rect()
        self.assertAlmostEqual(x1, 494.0 - zones.VISE_FIXED_JAW * 394.0)   # fixed jaw face
        self.assertAlmostEqual(x1 - x0, 60.0)
        self.assertAlmostEqual((y0 + y1) / 2.0, -140.0)                     # centred across
        self.assertAlmostEqual(y1 - y0, 125.0)

    def test_tool_goes_down_between_the_jaws_but_not_into_them(self):
        vise = _open_vise()
        x0, x1, _y0, _y1 = zones.vise_layout(vise).opening_rect()
        middle_x = (x0 + x1) / 2.0
        s = settings(vise, clearance=5.0)
        radius = 3.0     # 8 mm kept from each jaw: 44 mm of the 60 are free
        # Straight down the middle of the opening, to 10 mm above the jaw floor.
        hits, _ = zones.path_hits([(middle_x, -140.0, 0.0), (middle_x, -140.0, -110.0)], s, radius)
        self.assertEqual(hits, [])
        # Down past the floor (minus the clearance): refused.
        hits, _ = zones.path_hits([(middle_x, -140.0, 0.0), (middle_x, -140.0, -118.0)], s, radius)
        self.assertEqual([h.zone for h in hits], ["Vise"])
        # Sideways at that depth into the fixed jaw: refused.
        hits, _ = zones.path_hits([(middle_x, -140.0, -100.0), (x1 + 2.0, -140.0, -100.0)], s, radius)
        self.assertEqual([h.zone for h in hits], ["Vise"])
        # Down on the jaw itself: refused, as before.
        hits, _ = zones.path_hits([(x1 + 20.0, -140.0, 0.0), (x1 + 20.0, -140.0, -100.0)], s, radius)
        self.assertEqual([h.zone for h in hits], ["Vise"])

    def test_too_narrow_an_opening_lets_nothing_through(self):
        vise = _open_vise(opening=10.0)
        x0, x1, _y0, _y1 = zones.vise_layout(vise).opening_rect()
        s = settings(vise, clearance=5.0)
        hits, _ = zones.path_hits([((x0 + x1) / 2, -140.0, 0.0), ((x0 + x1) / 2, -140.0, -100.0)], s, 3.0)
        self.assertEqual([h.zone for h in hits], ["Vise"])

    def test_jog_down_into_the_opening(self):
        vise = _open_vise()
        x0, x1, _y0, _y1 = zones.vise_layout(vise).opening_rect()
        s = settings(vise, clearance=5.0)
        allowed, zone = zones.jog_limit(s, ((x0 + x1) / 2, -140.0, -70.0), 2, -100.0, 3.0)
        self.assertEqual(zone.name, "Vise")
        self.assertAlmostEqual(allowed, -(-70.0 - (-120.0 + 8.0)))   # to 8 mm over the floor

    def test_closed_vise_and_old_files_behave_as_before(self):
        # Saved before the vise settings: no opening, any footprint loads.
        small = zones.Zone("Small vise", "vise", 0.0, 100.0, -100.0, -50.0, z_top=-80.0).validated()
        self.assertEqual(len(zones.zone_boxes(small, 5.0)), 1)
        self.assertEqual(len(zones.zone_boxes(_open_vise(opening=0.0), 5.0)), 1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / zones.SETTINGS_FILE
            path.write_text('{"clearance": 5, "zones": [{"name": "Vise", "kind": "vise", '
                            '"x_min": 200, "x_max": 420, "y_min": -270, "y_max": -150, "z_top": -80}]}')
            loaded, problem = zones.load_settings(path)
        self.assertIsNone(problem)
        self.assertEqual(loaded.zones[0].vise_opening, 0.0)

    def test_validation(self):
        vise = _open_vise()
        for bad in (dict(vise_opening=500.0), dict(vise_opening=-1.0),
                    dict(vise_jaw_height=500.0), dict(vise_height=5.0), dict(z_top=None),
                    dict(vise_opening=float("nan"))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(vise, **bad).validated()

    def test_round_trip_keeps_the_vise_settings(self):
        vise = _open_vise(vise_stock=True, vise_stock_height=30.0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / zones.SETTINGS_FILE
            zones.save_settings(path, settings(vise))
            loaded, problem = zones.load_settings(path)
        self.assertIsNone(problem)
        self.assertEqual(loaded.zones[0], vise)


class ViseOnTableTest(unittest.TestCase):
    LIMITS = {"X": (0.0, 480.0), "Y": (-800.0, 0.0), "Z": (-210.0, 25.0)}

    def test_new_vise_stands_on_the_table(self):
        zone = zones.new_zone(zones.ZoneSettings(), "vise", limits=self.LIMITS)
        self.assertAlmostEqual(zone.z_top, -210.0 + zone.vise_height)
        self.assertTrue(zone.vise_on_table)
        layout = zones.vise_layout(zone)
        self.assertAlmostEqual(layout.bottom, -210.0)

    def test_without_z_limits_no_top(self):
        zone = zones.new_zone(zones.ZoneSettings(), "vise", limits={"X": (0, 1), "Y": (0, 1)})
        self.assertIsNone(zone.z_top)
        self.assertIsNone(zones.vise_on_table_top(zone, None))
        self.assertIsNone(zones.table_z({"Z": ("x",)}))

    def test_not_above_the_travel(self):
        zone = replace(zones.new_zone(zones.ZoneSettings(), "vise"), vise_height=400.0, z_top=0.0)
        self.assertEqual(zones.vise_on_table_top(zone, self.LIMITS), 25.0)

    def test_on_table_places_only_vises_that_follow_the_table(self):
        vise = replace(zones.new_zone(zones.ZoneSettings(), "vise"), z_top=0.0, vise_height=100.0)
        measured = replace(vise, name="Measured", vise_on_table=False)
        clamp = replace(vise, name="Clamp", kind="clamp")
        settings = zones.ZoneSettings(zones=(vise, measured, clamp))
        placed = zones.on_table(settings, self.LIMITS)
        self.assertEqual([z.z_top for z in placed.zones], [-110.0, 0.0, 0.0])
        self.assertIs(zones.on_table(settings, None), settings)
        self.assertIs(zones.on_table(placed, self.LIMITS), placed)

    def test_old_files_follow_the_table(self):
        # A zones file from before vise_on_table: its vise stands on the table.
        zone = zones._zone_from_dict({"name": "Vise", "kind": "vise", "x_min": 0, "x_max": 330,
                                      "y_min": -200, "y_max": -100, "z_top": 0.0})
        self.assertTrue(zone.vise_on_table)
        with self.assertRaises(ValueError):
            replace(zone, vise_on_table="yes").validated()


class ViseStockTest(unittest.TestCase):
    def test_stock_from_ncam_along_the_jaws(self):
        vise = zones.stock_from_ncam(_open_vise(), (80.0, 100.0, 25.0))
        self.assertEqual((vise.vise_opening, vise.vise_stock_width, vise.vise_stock_height),
                         (80.0, 100.0, 25.0))
        self.assertTrue(vise.vise_stock)
        x0, x1, y0, y1, z0, z1 = zones.stock_rect(vise)
        self.assertAlmostEqual(x1 - x0, 80.0)
        self.assertAlmostEqual(y1 - y0, 100.0)
        self.assertAlmostEqual((z0, z1), (-120.0, -95.0))
        with self.assertRaises(ValueError):
            zones.stock_from_ncam(_open_vise(), (0.0, 0.0, 0.0))

    def test_stock_needs_an_opening(self):
        with self.assertRaises(ValueError):
            replace(_open_vise(opening=0.0), vise_stock=True, vise_stock_height=20.0).validated()

    def test_jogs_stop_at_the_stock_but_programs_may_cut_it(self):
        vise = zones.stock_from_ncam(_open_vise(), (80.0, 80.0, 25.0))
        x0, x1, *_ = zones.stock_rect(vise)
        s = settings(vise, clearance=5.0)
        above = ((x0 + x1) / 2, -140.0, -60.0)
        # Jog down: stops on the stock's top (touch-off height), not before.
        allowed, zone = zones.jog_limit(s, above, 2, -50.0, 3.0, include_stock=True)
        self.assertEqual(zone.name, "Vise stock")
        self.assertAlmostEqual(allowed, -35.0)          # -60 -> -95
        # Without the stock (programs, MDI): it goes on, to the opening's floor margin.
        allowed, zone = zones.jog_limit(s, above, 2, -60.0, 3.0)
        self.assertEqual(zone.name, "Vise")
        self.assertAlmostEqual(allowed, -52.0)          # -60 -> -112 (floor -120 + 5 + 3)
        hits, _ = zones.path_hits([above, ((x0 + x1) / 2, -140.0, -100.0)], s, 3.0)
        self.assertEqual(hits, [])
        # Sideways into the stock's side at its height: stopped by the tool radius.
        side = (x0 + 20.0, -140.0 - 40.0 - 10.0, -100.0)
        allowed, zone = zones.jog_limit(s, side, 1, 30.0, 3.0, include_stock=True)
        self.assertEqual(zone.name, "Vise stock")
        self.assertAlmostEqual(allowed, 7.0)            # stock side y -180, minus radius 3

    def test_guard_jogs_use_the_stock(self):
        QCoreApplication.instance() or QCoreApplication([])
        vise = zones.stock_from_ncam(_open_vise(), (80.0, 100.0, 25.0))
        x0, x1, *_ = zones.stock_rect(vise)
        bridge = _FakeBridge()
        guard = ZoneGuard(bridge, _Store(settings(vise)))
        # 2 mm above the stock: a 5 mm step down is shortened to it.
        bridge.machinePositionChanged.emit((x0 + x1) / 2, -140.0, -93.0)
        self.assertTrue(guard.jog("Z", -1, 5.0, 10.0))
        self.assertEqual(bridge.calls[-1], ("step", "Z", -1, 2.0))
        # On its top: down is refused, up is free.
        bridge.machinePositionChanged.emit((x0 + x1) / 2, -140.0, -95.0)
        self.assertFalse(guard.jog("Z", -1, 5.0, 10.0))
        self.assertTrue(guard.jog("Z", 1, 5.0, 10.0))


if __name__ == "__main__":
    unittest.main()


class ViseWidthAndParallelsTest(unittest.TestCase):
    def test_zone_is_as_wide_as_the_jaws(self):
        vise = zones.vise_with_jaw_width(_open_vise(), 100.0)
        self.assertEqual((vise.y_min, vise.y_max), (-190.0, -90.0))     # around the same middle
        self.assertEqual(vise.width, 394.0)
        layout = zones.vise_layout(vise)
        self.assertEqual((layout.b0, layout.b1), (-190.0, -90.0))
        with self.assertRaises(ValueError):
            zones.vise_with_jaw_width(vise, 5.0)

    def test_jog_along_the_opening_and_out_of_its_ends(self):
        vise = _open_vise()
        x0, x1, _y0, _y1 = zones.vise_layout(vise).opening_rect()
        s = settings(vise, clearance=5.0)
        # Between the jaws, 10 mm over the floor: Y goes right through the
        # vise's width and out (no jaw across the vise there).
        allowed, zone = zones.jog_limit(s, ((x0 + x1) / 2, -140.0, -110.0), 1, 200.0, 3.0)
        self.assertIsNone(zone)
        self.assertEqual(allowed, 200.0)
        hits, _ = zones.path_hits([((x0 + x1) / 2, -300.0, -110.0), ((x0 + x1) / 2, 0.0, -110.0)], s, 3.0)
        self.assertEqual(hits, [])

    def test_stock_sits_on_the_parallels(self):
        vise = replace(zones.stock_from_ncam(_open_vise(), (60.0, 80.0, 25.0)),
                       vise_parallels=True, vise_parallel_height=20.0).validated()
        rects = zones.parallel_rects(vise)
        self.assertEqual(len(rects), 2)
        layout = zones.vise_layout(vise)
        for x0, x1, y0, y1, z0, z1 in rects:
            self.assertAlmostEqual(x1 - x0, zones.PARALLEL_THICKNESS)
            self.assertEqual((y0, y1), (layout.b0, layout.b1))
            self.assertEqual((z0, z1), (-120.0, -100.0))
        self.assertAlmostEqual(rects[0][0], layout.moving_inner)
        self.assertAlmostEqual(rects[1][1], layout.fixed_inner)
        *_xy, z0, z1 = zones.stock_rect(vise)
        self.assertEqual((z0, z1), (-100.0, -75.0))

    def test_tool_keeps_out_of_the_parallels(self):
        vise = replace(_open_vise(), vise_parallels=True, vise_parallel_height=20.0).validated()
        x0, x1, _y0, _y1 = zones.vise_layout(vise).opening_rect()
        s = settings(vise, clearance=5.0)
        # Down the middle: 60 mm opening, 6 mm parallels + 8 mm margin each side: still free.
        hits, _ = zones.path_hits([((x0 + x1) / 2, -140.0, 0.0), ((x0 + x1) / 2, -140.0, -110.0)], s, 3.0)
        self.assertEqual(hits, [])
        # Down next to a parallel: stopped above it (top -100, plus the margin).
        allowed, zone = zones.jog_limit(s, (x0 + 10.0, -140.0, -70.0), 2, -50.0, 3.0)
        self.assertEqual(zone.name, "Vise")
        self.assertAlmostEqual(allowed, -22.0)          # -70 -> -92

    def test_parallels_validation(self):
        vise = _open_vise()
        for bad in (dict(vise_parallel_height=40.0), dict(vise_parallel_height=0.0),
                    dict(vise_opening=10.0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(vise, vise_parallels=True, **{"vise_parallel_height": 20.0, **bad}).validated()

    def test_smaller_size_lowers_too_high_parallels(self):
        vise = replace(zones.vise_sized(_open_vise(), "6in"), vise_parallels=True,
                       vise_parallel_height=40.0).validated()
        small = zones.vise_sized(vise, "4in")
        self.assertLess(small.vise_parallel_height, small.vise_jaw_height)

    def test_size_labels_follow_the_machine_unit(self):
        self.assertEqual(zones.vise_size_label("5in", "in"), '5"')
        self.assertEqual(zones.vise_size_label("5in", "mm"), "125 mm")
        self.assertEqual(zones.vise_size_label("6in"), "152 mm")

    def test_stock_transparency_is_clamped(self):
        from cnc_ui import viewport_config as vc
        self.assertEqual(vc.clamp_stock_transparency(150), vc.MAX_STOCK_TRANSPARENCY)
        self.assertEqual(vc.clamp_stock_transparency(-5), 0)
        self.assertEqual(vc.clamp_stock_transparency("junk"), vc.DEFAULT_GLOBALS["stock_transparency"])
        self.assertAlmostEqual(vc.stock_opacity(25), 0.75)

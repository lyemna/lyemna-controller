# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ncCam chamfers (cnc_ui/nccam/chamfers.py, the planner's "Cut chamfers"
operation, the V-bit in the simulation), parts read by a plugin's CAD
kernel (cnc_ui/nccam/kernel_mesh.py) and the smooth simulated stock
(NcCamView._smooth_poly).

Run: QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_nccam_chamfers
"""

import base64
import math
import os
import struct
import sys
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui.nccam import chamfers, kernel_mesh, materials, model, planner, simulate  # noqa: E402
from cnc_ui.nccam.heightmap import NO_PART  # noqa: E402
from cnc_ui.nccam.step_reader import Face, Mesh, StepError, read_step  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "nccam"
_APP = QApplication.instance() or QApplication([])

FLAT = materials.CamTool(1, "6mm flat", 6.0, "flat", 2, 22.0)
V90 = materials.CamTool(5, "V-bit 90", 12.0, "vbit", 2, 6.0, 90.0, 0.2)
V60 = materials.CamTool(6, "V-bit 60", 12.0, "vbit", 2, 10.0, 60.0, 0.1)

_PARTS = {}


def _part(name):
    if name not in _PARTS:
        part = model.orient(read_step(FIXTURES / f"{name}.step"))
        _PARTS[name] = (part, model.analyze(part))
    return _PARTS[name]


def _plan(name, tools):
    part, features = _part(name)
    setup = planner.Setup(stock_size=planner.fit_stock(part.size))
    ops = planner.default_operations(features, part.size, setup, tools)
    return part, features, ops, planner.plan(part, features, setup, ops, tools)


def _fillet_part():
    """A block whose top front edge is rounded (r 3): a face whose slope
    goes from flat to vertical - not a chamfer."""
    faces, verts, tris, owner = [], [], [], []

    def add_face(kind, points, triangles, **attrs):
        base = len(verts)
        verts.extend(points)
        tris.extend([[base + a, base + b, base + c] for a, b, c in triangles])
        owner.extend([len(faces)] * len(triangles))
        faces.append(Face(len(faces), kind, **attrs))

    r, n = 3.0, 12
    pts, tr = [], []
    for i in range(n + 1):
        a = math.pi / 2 * i / n          # from the top (0) to the front (90°)
        y, z = 3.0 - r * math.sin(a), 7.0 + r * math.cos(a)
        pts += [(0.0, y, z), (20.0, y, z)]
    for i in range(n):
        a, b = 2 * i, 2 * i + 2
        tr += [(a, b + 1, a + 1), (a, b, b + 1)]
    add_face("cylinder", pts, tr, axis=np.array([1.0, 0, 0]), origin=np.array([0.0, 3.0, 7.0]), radius=r)
    mesh = Mesh(np.array(verts, dtype=float), np.array(tris), np.array(owner), faces, "fillet")
    return model.Part(mesh, np.eye(3), mesh.vertices.max(axis=0))


class ChamferFindTest(unittest.TestCase):
    def test_ring_cones(self):
        # The ring from the CAD Kernel plugin: a 2 mm × 45° chamfer round
        # its outside, 1 mm × 45° round its hole - both cones.
        part, features = _part("ring-chamfers")
        found = {c.size: c for c in features.chamfers}
        self.assertEqual(sorted(found), [1.0, 2.0])
        for size, inward in ((2.0, False), (1.0, True)):
            c = found[size]
            self.assertAlmostEqual(c.angle, 45.0, delta=0.05)
            self.assertEqual(c.tip_angle, 90.0)
            self.assertEqual(len(c.paths), 1)
            path = c.paths[0]
            self.assertTrue(path.closed)
            # On the circle at the chamfer's foot, resampled round (not the
            # mesh's facets), the "away" side out of the part.
            centre = part.size[:2] / 2
            rel = path.points[:, :2] - centre
            radius = np.hypot(*rel.T)
            self.assertLess(np.ptp(radius), 0.02)
            np.testing.assert_allclose(path.points[:, 2], c.bottom, atol=1e-6)
            radial = (rel / radius[:, None] * path.air).sum(axis=1)
            self.assertTrue(((radial < -0.99) if inward else (radial > 0.99)).all())
            steps = np.diff(np.arctan2(rel[:, 1], rel[:, 0]))
            steps = np.abs((steps + math.pi) % (2 * math.pi) - math.pi)
            self.assertLess(steps.max(), math.radians(1.5))

    def test_planes_and_corner_cones_chain_into_loops(self):
        _part_, features = _part("chamfered")
        (c,) = features.chamfers
        self.assertEqual(len(c.faces), 4)
        (path,) = c.paths
        self.assertTrue(path.closed)
        self.assertAlmostEqual(path.length, 200.0, places=3)
        # A plate with rounded corners (cones) between the four sides,
        # a coarse mesh on them; one loop round the outline + 5 holes.
        _part_, features = _part("rounded-chamfers")
        (c,) = features.chamfers
        self.assertTrue(all(p.closed for p in c.paths))
        self.assertEqual(len(c.paths), 6)
        self.assertAlmostEqual(c.angle, 45.0, delta=0.01)

    def test_a_fillet_is_not_a_chamfer(self):
        part = _fillet_part()
        self.assertEqual(chamfers.find_chamfers(part, [0]), [])

    def test_no_chamfers_on_flat_parts(self):
        for name in ("bracket", "plate", "stepped"):
            with self.subTest(name):
                self.assertEqual(_part(name)[1].chamfers, [])

    def test_described(self):
        lines = model.describe(_part("ring-chamfers")[1])
        self.assertIn(("slope", "Chamfer 2 mm × 45°, 121 mm long (V-bit 90°)"), lines)


class VbitTest(unittest.TestCase):
    def test_tip_angle_from_the_name(self):
        for text, angle in (("V-bit 90°", 90.0), ("vbit 60 deg", 60.0), ("chamfer V90", 90.0),
                            ("V-bit", None), ("V-bit 12mm 3F", None), ("V-bit 200°", None)):
            with self.subTest(text):
                tool = materials.tool_from_table(SimpleNamespace(number=4, name=text, comment=text, diameter=12.0))
                self.assertEqual(tool.kind, "vbit")
                self.assertEqual(tool.tip_angle, angle)

    def test_tip_from_the_library(self):
        library = SimpleNamespace(cam_info=lambda n: ("vbit", 2, 6.0), cam_tip=lambda n: (60.0, 0.1))
        tool = materials.tool_from_table(SimpleNamespace(number=4, name="x", comment="", diameter=12.0), library)
        self.assertEqual((tool.tip_angle, tool.tip_diameter), (60.0, 0.1))
        self.assertAlmostEqual(tool.cone_height, 5.95 / math.tan(math.radians(30)))

    def test_library_cam_tip(self):
        from cnc_ui import tool_library as tl
        from cnc_ui.tool_table import Tool

        lib = tl.default_library().with_setup(4, tl.ToolSetup("vbit-60")).with_setup(2, tl.ToolSetup("ball-6-2f"))
        self.assertEqual(lib.cam_tip(4), (60.0, 0.1))
        self.assertIsNone(lib.cam_tip(2))           # not a V-bit
        vbit = materials.tool_from_table(Tool(4, 4, 12.0, comment="anything"), lib)
        self.assertEqual((vbit.kind, vbit.tip_angle, vbit.tip_diameter), ("vbit", 60.0, 0.1))

    def test_stamp_is_a_cone(self):
        stock = simulate.Stock((20.0, 20.0, 10.0), cell=0.1)
        stamp = stock.stamp_for(V90)
        d = (np.arange(-stamp.half, stamp.half + 1) * 0.1)
        row = stamp.lift[stamp.half]
        # Flat for the tip's 0.1 mm radius, then 45°: lift = distance - 0.1.
        inside = np.abs(d) <= 6.0
        np.testing.assert_allclose(row[inside], np.maximum(0.0, np.abs(d[inside]) - 0.1), atol=1e-9)
        self.assertTrue(np.isinf(row[~inside]).all())
        # Another angle is another stamp.
        self.assertIsNot(stock.stamp_for(V60), stamp)


class ChamferPlanTest(unittest.TestCase):
    def test_v_bit_cuts_the_chamfers_without_gouging(self):
        for name in ("ring-chamfers", "chamfered", "rounded-chamfers"):
            with self.subTest(name):
                part, features, ops, program = _plan(name, [FLAT, V90, V60])
                (op,) = [o for o in ops if o.key.startswith("chamfers:")]
                self.assertEqual((op.key, op.tool, op.enabled), ("chamfers:90", V90.number, True))
                keys = [p.key for p in program.paths]
                self.assertIn("chamfers:90", keys)
                # Before the cut-out, while the part is still held all round.
                self.assertLess(keys.index("chamfers:90"), keys.index("outline"))
                result = simulate.run_checks(program, features.heights, features.grid, program.part_offset)
                self.assertEqual(result.rapid_hits, [])
                self.assertEqual(result.gouge_cells, 0)
                self.assertNotIn("Sloped or curved", " ".join(t for _ok, t in program.notes))

    def test_tip_runs_on_the_lower_edge(self):
        part, features, _ops, program = _plan("chamfered", [FLAT, V90])
        (c,) = features.chamfers
        path = next(p for p in program.paths if p.key.startswith("chamfers:"))
        cuts = np.vstack([s.points for s in path.segments if not s.rapid])
        deepest = cuts[np.isclose(cuts[:, 2], c.bottom)]
        self.assertGreater(len(deepest), 3)
        # The tip's flat (0.1 mm) beside the edge, on the side away from the
        # part, mitred at the corners.
        edge = c.paths[0].points[:, :2] + program.part_offset[:2]
        lo, hi = edge.min(axis=0), edge.max(axis=0)
        xy = deepest[:, :2]
        outside = np.minimum(np.minimum(xy[:, 0] - lo[0], hi[0] - xy[:, 0]),
                             np.minimum(xy[:, 1] - lo[1], hi[1] - xy[:, 1]))
        np.testing.assert_allclose(outside, -0.1, atol=1e-6)

    def test_without_a_matching_v_bit(self):
        part, features, ops, program = _plan("chamfered", [FLAT, V60])
        (op,) = [o for o in ops if o.key.startswith("chamfers:")]
        self.assertFalse(op.enabled)
        self.assertIsNone(op.tool)
        self.assertIn("no 90° V-bit", op.detail)
        # Its faces are left to the 3D finish (off), and the notes say so.
        self.assertTrue(any(o.key == "slopes" for o in ops))
        self.assertIn("Sloped or curved", " ".join(t for _ok, t in program.notes))
        # A short cone can't reach a 2 mm chamfer's top.
        short = materials.CamTool(7, "V90 small", 3.0, "vbit", 2, 1.0, 90.0, 0.0)
        self.assertIsNone(planner.vbit_for([short], features.chamfers[0]))

    def test_wrong_v_bit_chosen_by_hand_is_skipped(self):
        part, features = _part("chamfered")
        setup = planner.Setup(stock_size=planner.fit_stock(part.size))
        ops = planner.default_operations(features, part.size, setup, [FLAT, V90, V60])
        for o in ops:
            if o.key.startswith("chamfers:"):
                o.tool = V60.number
        program = planner.plan(part, features, setup, ops, [FLAT, V90, V60])
        self.assertNotIn("chamfers:90", [p.key for p in program.paths])
        self.assertIn("it needs 90°", " ".join(t for _ok, t in program.notes))

    def test_v_bits_only_for_chamfers(self):
        # Pockets, holes and the outline never pick a V-bit.
        part, features = _part("bracket")
        setup = planner.Setup(stock_size=planner.fit_stock(part.size))
        for o in planner.default_operations(features, part.size, setup, [V90, FLAT]):
            self.assertNotEqual(o.tool, V90.number, o.key)


# -- a plugin's CAD kernel ------------------------------------------------------

def _b64(fmt, values):
    return base64.b64encode(struct.pack(f"<{len(values)}{fmt}", *values)).decode("ascii")


def _reply(**changes):
    """A kernel reply: one tetrahedron, its 4 faces planes."""
    points = [0, 0, 0, 10, 0, 0, 0, 10, 0, 0, 0, 10]
    triangles = [0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3]
    faces = [{"kind": "plane", "area": 50.0, "normal": [0, 0, -1]},
             {"kind": "plane", "area": 50.0, "normal": [0, -1, 0]},
             {"kind": "plane", "area": 50.0, "normal": [-1, 0, 0]},
             {"kind": "cone", "area": 86.6, "origin": [0, 0, 0], "axis": [0, 0, 1], "radius": 1.0,
              "outward": True, "semi_angle": 0.7}]
    reply = {"mesh": {"points": _b64("d", points), "triangles": _b64("I", triangles),
                      "face_ids": _b64("I", [0, 1, 2, 3])},
             "faces": faces, "units": "mm"}
    for key, value in changes.items():
        if key in reply["mesh"]:
            reply["mesh"][key] = value
        else:
            reply[key] = value
    return reply


class KernelMeshTest(unittest.TestCase):
    def test_reply_to_mesh(self):
        mesh = kernel_mesh.mesh_from_reply(_reply(), "tetra")
        self.assertEqual(mesh.vertices.shape, (4, 3))
        self.assertEqual(mesh.triangles.shape, (4, 3))
        self.assertEqual(mesh.triangle_face.tolist(), [0, 1, 2, 3])
        self.assertEqual([f.kind for f in mesh.faces], ["plane", "plane", "plane", "cone"])
        np.testing.assert_allclose(mesh.faces[0].normal, [0, 0, -1])
        self.assertTrue(mesh.faces[3].outward)
        self.assertEqual(mesh.name, "tetra")

    def test_refuses_bad_replies(self):
        bad = [
            "not a dict",
            _reply(points="@@@"),
            _reply(points=_b64("d", [0.0] * 11)),                      # cut short
            _reply(points=_b64("d", [float("nan")] + [0.0] * 11)),
            _reply(points=_b64("d", [1e9] * 12)),
            _reply(triangles=_b64("I", [0, 2, 9] + [0] * 9)),           # no point 9
            _reply(face_ids=_b64("I", [0, 1, 2])),                      # one short
            _reply(face_ids=_b64("I", [0, 1, 2, 7])),                   # no face 7
            _reply(units="inch"),
            _reply(faces=[]),
            _reply(faces=[{"kind": "nurbs?"}] * 4),
            _reply(faces=[{"kind": "plane", "area": 1.0, "normal": [0, 0, 0]}] * 4),
            _reply(faces=[{"kind": "cylinder", "area": 1.0, "origin": [0, 0, 0], "axis": [0, 0, 1],
                           "radius": 1.0, "outward": "yes"}] * 4),
        ]
        for reply in bad:
            with self.subTest(reply=str(reply)[:60]), self.assertRaises(kernel_mesh.KernelMeshError):
                kernel_mesh.mesh_from_reply(reply)

    def test_read_part_prefers_the_kernel_and_falls_back(self):
        path = FIXTURES / "chamfered.step"
        mesh = kernel_mesh.read_part(path, lambda p: ("CAD Kernel", _reply()))
        self.assertIn("CAD kernel", mesh.warnings[0])
        self.assertEqual(len(mesh.triangles), 4)

        def broken(_path):
            raise RuntimeError("worker stopped")

        mesh = kernel_mesh.read_part(path, broken)
        self.assertIn("couldn't read it (worker stopped)", mesh.warnings[0])
        self.assertGreater(len(mesh.triangles), 4)          # ncCam's own reader
        # Not installed: the plugin answers None, ncCam reads it, no warning.
        mesh = kernel_mesh.read_part(path, lambda p: ("CAD Kernel", None))
        self.assertFalse(any("kernel" in w.lower() for w in mesh.warnings))
        # A bad reply is a failure like any other.
        mesh = kernel_mesh.read_part(path, lambda p: ("CAD Kernel", _reply(units="inch")))
        self.assertIn("millimetres", mesh.warnings[0])

    def test_both_readers_fail(self):
        def broken(_path):
            raise RuntimeError("no kernel")

        with self.assertRaisesRegex(StepError, "CAD kernel couldn't read it either: no kernel"):
            kernel_mesh.read_part(ROOT / "tests" / "missing.step", broken)


# -- the smooth simulated stock -------------------------------------------------


class StampPlacementTest(unittest.TestCase):
    """Stamps go where the tool really is in its cell (simulate.PHASES),
    not on the nearest cell centre; the grid's size is the operator's
    (Settings > 3D View > ncCam Simulation Detail)."""

    def _cone_error(self, phases):
        # A V-bit's 45° wall along a line between cell centres.
        vbit = materials.CamTool(5, "V90", 12.0, "vbit", tip_angle=90.0)
        exact_y = 10.13
        with mock.patch.object(simulate, "PHASES", phases):
            stock = simulate.Stock((30.0, 20.0, 6.0), cell=0.4)
            stock.cut(np.array([[5.0, exact_y, 1.0], [25.0, exact_y, 1.0]]), vbit)
        xs, ys = stock.grid.xs(), stock.grid.ys()
        col = int(np.argmin(np.abs(xs - 15.0)))
        rows = (ys > exact_y + 0.5) & (ys < exact_y + 4.0)
        return float(np.abs(stock.heights[rows, col] - (1.0 + ys[rows] - exact_y)).max())

    def test_wall_where_the_tool_is(self):
        snapped, placed = self._cone_error(1), self._cone_error(simulate.PHASES)
        self.assertLess(placed, snapped * 0.75)   # the old ribs (0.07 mm here), smaller
        self.assertLess(placed, 0.06)

    def test_retract_from_a_cut_is_not_a_rapid_hit(self):
        stock = simulate.Stock((40.0, 20.0, 5.0), cell=0.2)
        tool = materials.CamTool(1, "6mm", 6.0)
        stock.cut(np.array([[5.0, 10.07, 2.0], [30.03, 10.07, 2.0]]), tool)
        self.assertIsNone(stock.rapid_hits(np.array([[30.03, 10.07, 2.0], [30.03, 10.07, 10.0]]), tool))

    def test_detail_setting(self):
        from cnc_ui import viewport_config
        self.assertEqual(simulate.sim_cell((93.0, 99.0, 2.0)), 0.2)
        cells, min_cell = viewport_config.SIM_DETAIL["fine"]
        self.assertAlmostEqual(simulate.sim_cell((93.0, 99.0, 2.0), cells, min_cell), 0.12375)
        self.assertEqual(simulate.sim_cell((800.0, 600.0, 20.0), 500, 0.2), 1.0)   # capped
        with mock.patch.object(viewport_config, "load_globals", return_value={"nccam_sim_detail": "junk"}):
            self.assertEqual(viewport_config.sim_detail(), viewport_config.SIM_DETAIL["normal"])
        with mock.patch.object(viewport_config, "load_globals", return_value={"nccam_sim_detail": "finest"}):
            self.assertEqual(viewport_config.sim_detail(), viewport_config.SIM_DETAIL["finest"])


class SmoothStockTest(unittest.TestCase):
    def test_material_field(self):
        reach = np.array([[5.0, 5.0, NO_PART, NO_PART]])
        cut = np.array([[5.05, 6.0, 0.0, 3.0]])
        field = simulate.material_field(cut, reach)
        self.assertEqual((field > 0).tolist(), [[False, True, False, True]])

    def test_stopped_playback_draws_the_smooth_surface(self):
        from cnc_ui.theme import NCCAM_STOCK_COLOR
        from cnc_ui.widgets.nccam_view import NcCamView

        part, features, _ops, program = _plan("ring-chamfers", [FLAT])
        view = NcCamView()
        view.show_part(part.mesh, program.part_offset)
        stock = simulate.Stock(program.stock_size)
        heights = simulate.part_on_grid(features.heights, features.grid, program.part_offset, stock.grid)
        view.show_simulation(stock, NCCAM_STOCK_COLOR, heights)
        for path in program.paths:
            for seg in path.segments:
                if not seg.rapid:
                    stock.cut(seg.points, path.tool)
        mapper = view._actors["sim"].GetMapper()
        view.update_simulation(stock)
        self.assertIs(mapper.GetInput(), view._sim["poly"])
        view.update_simulation(stock, smooth=True)
        smooth = mapper.GetInput()
        self.assertIsNot(smooth, view._sim["poly"])
        self.assertGreater(smooth.GetNumberOfCells(), 0)
        self.assertIsNotNone(smooth.GetPointData().GetNormals())
        # Never below the bed, never above the stock.
        z = np.array([smooth.GetPoint(i)[2] for i in range(smooth.GetNumberOfPoints())])
        self.assertGreaterEqual(z.min(), -program.setup.overcut - 1e-6)
        self.assertLessEqual(z.max(), program.stock_size[2] + 1e-6)
        # Built once per state of the stock; playing again shows the quads.
        view.update_simulation(stock, smooth=True)
        self.assertIs(mapper.GetInput(), smooth)
        view.update_simulation(stock, smooth=False)
        self.assertIs(mapper.GetInput(), view._sim["poly"])


if __name__ == "__main__":
    unittest.main()

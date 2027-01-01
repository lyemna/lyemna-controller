# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tool library (cnc_ui/tool_library.py): checks, file round trip, the
outlines the 3D views revolve, Fusion 360 import and what ncCam reads."""

import json
import os
import tempfile
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path

from cnc_ui import tool_library as tl
from cnc_ui.nccam import materials
from cnc_ui.tool_table import Tool


def _fusion_entry(type_name, unit="millimeters", **geometry):
    base = {"DC": 6.0, "NOF": 2, "LCF": 20.0, "OAL": 60.0, "SFDM": 6.0, "shoulder-length": 22.0}
    base.update(geometry)
    return {"type": type_name, "unit": unit, "description": f"test {type_name}", "BMC": "carbide",
            "vendor": "Acme", "product-id": "A-1", "geometry": base,
            # The holder has its own unit: an inch tool in a metric holder.
            "holder": {"description": "ER20 test", "unit": "millimeters",
                       "segments": [{"height": 4, "lower-diameter": 28, "upper-diameter": 34},
                                    {"height": 15, "lower-diameter": 34, "upper-diameter": 34}]}}


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.lib = tl.default_library()
        self.tmp = Path(tempfile.mkdtemp())

    def test_default_library_is_valid(self):
        self.assertGreaterEqual(len(self.lib.cutters), 10)
        self.assertGreaterEqual(len(self.lib.holders), 5)
        self.assertIsNotNone(self.lib.cutter(self.lib.defaults.cutter))
        self.assertIsNotNone(self.lib.holder(self.lib.defaults.holder))
        # Every type can be created and is valid as made.
        for kind in tl.CUTTER_TYPES:
            tl.new_cutter(kind.key).validated()
        tl.new_holder().validated()

    def test_round_trip(self):
        lib = self.lib.with_setup(3, tl.ToolSetup("ball-6-2f", "er20-nut", 25.0))
        path = self.tmp / tl.SETTINGS_FILE
        tl.save_library(path, lib)
        loaded, problem = tl.load_library(path)
        self.assertIsNone(problem)
        self.assertEqual(loaded, lib)
        self.assertEqual(loaded.setup(3).stickout, 25.0)

    def test_missing_and_bad_files(self):
        lib, problem = tl.load_library(self.tmp / "none.json")
        self.assertIsNone(problem)
        self.assertEqual(lib, self.lib)
        for text in ("not json", json.dumps({"format": "other"}),
                     json.dumps({"format": tl.FORMAT, "version": 99}),
                     json.dumps({"format": tl.FORMAT, "version": 1, "cutters": [{"id": "x", "diameter": -1}]}),
                     json.dumps({"format": tl.FORMAT, "version": 1, "tools": {"1": {"cutter": "missing"}}})):
            path = self.tmp / "bad.json"
            path.write_text(text, encoding="utf-8")
            lib, problem = tl.load_library(path)
            self.assertIsNotNone(problem, text)
            self.assertEqual(lib, self.lib)

    def test_file_size_limit(self):
        path = self.tmp / "big.json"
        with open(path, "wb") as handle:
            handle.seek(tl.MAX_FILE_BYTES + 1)
            handle.write(b"\0")
        _lib, problem = tl.load_library(path)
        self.assertIn("larger", problem)

    def test_cutter_checks(self):
        good = self.lib.cutter("flat-6-2f")
        bad = (
            dict(diameter=0.0),
            dict(diameter=float("nan")),
            dict(diameter=True),
            dict(flutes=0),
            dict(shoulder_length=10.0),            # shorter than the flutes
            dict(overall_length=24.0),             # not longer than the shoulder
            dict(name="x" * 200),
            dict(name="bad\nname"),
            dict(material="unobtainium"),
            dict(type="spoon"),
            dict(id="../etc"),
        )
        for change in bad:
            with self.assertRaises(tl.LibraryError, msg=change):
                replace(good, **change).validated()
        with self.assertRaises(tl.LibraryError):
            replace(self.lib.cutter("bull-6-r1"), corner_radius=4.0).validated()
        with self.assertRaises(tl.LibraryError):
            replace(self.lib.cutter("vbit-90"), tip_diameter=12.0).validated()

    def test_holder_checks(self):
        holder = self.lib.holder("er20-nut")
        with self.assertRaises(tl.LibraryError):
            replace(holder, segments=()).validated()
        with self.assertRaises(tl.LibraryError):
            replace(holder, segments=(tl.Segment(0.0, 10, 10),)).validated()
        with self.assertRaises(tl.LibraryError):
            replace(holder, segments=(tl.Segment(300.0, 10, 10),) * 3).validated()

    def test_delete_moves_users_to_defaults(self):
        lib = self.lib.with_setup(1, tl.ToolSetup("ball-3-2f", "er11-nut"))
        lib = lib.without_cutter("ball-3-2f").without_holder("er11-nut").validated()
        self.assertEqual(lib.setup(1), tl.ToolSetup())
        lib = lib.without_cutter(lib.defaults.cutter).validated()
        self.assertEqual(lib.defaults.cutter, "")

    def test_resolve(self):
        # No bit of its own: the default bit at the table's diameter.
        cutter, holder, _stickout = self.lib.resolve(7, 3.175)
        self.assertEqual(cutter.type, "flat")
        self.assertAlmostEqual(cutter.diameter, 3.175)
        self.assertEqual(holder.id, self.lib.defaults.holder)
        # Its own bit wins, at the bit's size.
        lib = self.lib.with_setup(7, tl.ToolSetup("vbit-90", "", 200.0))
        cutter, _holder, stickout = lib.resolve(7, 3.175)
        self.assertEqual(cutter.id, "vbit-90")
        # The stickout can't let go of the bit.
        self.assertLessEqual(stickout, cutter.overall_length)

    def test_outlines_are_closed_on_the_axis(self):
        for c in self.lib.cutters + tuple(tl.new_cutter(k.key) for k in tl.CUTTER_TYPES):
            for part, outline in tl.cutter_outlines(c):
                self.assertEqual(outline[0][0], 0.0, (c.id, part))
                self.assertEqual(outline[-1][0], 0.0, (c.id, part))
                self.assertTrue(all(r >= 0 for r, _z in outline))
                self.assertLessEqual(max(r for r, _z in outline),
                                     max(c.diameter, c.shank_diameter) / 2 + 1e-9, (c.id, part))
            # The tip touches z = 0 and the shank ends at the overall length.
            parts = dict(tl.cutter_outlines(c))
            self.assertEqual(min(z for _r, z in parts["flute"]), 0.0)
            self.assertAlmostEqual(max(z for _r, z in parts["shank"]), c.overall_length)
        for h in self.lib.holders:
            outline = tl.holder_outline(h)
            self.assertAlmostEqual(outline[-1][1], h.height)
        parts = tl.tool_outlines(self.lib.cutter("flat-6-2f"), self.lib.holder("er20-nut"), 30.0)
        holder = dict(parts)["holder"]
        self.assertAlmostEqual(min(z for _r, z in holder), 30.0)

    def test_ball_and_vbit_shapes(self):
        ball = dict(tl.cutter_outlines(self.lib.cutter("ball-6-2f")))["flute"]
        # Halfway up the ball, the radius follows the sphere.
        for r, z in ball:
            if 0 < z < 3.0:
                # Outline points are rounded to 1e-6 mm.
                self.assertAlmostEqual(r * r + (z - 3.0) ** 2, 9.0, places=4)
        vbit = dict(tl.cutter_outlines(self.lib.cutter("vbit-90")))["flute"]
        self.assertIn((0.1, 0.0), vbit)
        self.assertIn((6.0, 5.9), vbit)

    def test_cam_info_for_ncam(self):
        lib = self.lib.with_setup(2, tl.ToolSetup("ball-6-2f")).with_setup(99, tl.ToolSetup("probe-2"))
        ball = materials.tool_from_table(Tool(2, 2, 6.0, comment="something"), lib)
        self.assertEqual((ball.kind, ball.flutes, ball.cut_length), ("ball", 2, 22.0))
        self.assertIsNone(materials.tool_from_table(Tool(99, 99, 2.0, comment="probe"), lib))
        # No bit set: the name still tells.
        named = materials.tool_from_table(Tool(5, 5, 3.0, comment="1F CL12 flat"), lib)
        self.assertEqual((named.kind, named.flutes, named.cut_length), ("flat", 1, 12.0))


class FusionImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def _write(self, data, name="lib.json"):
        path = self.tmp / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_import_types_units_and_holders(self):
        data = {"data": [
            _fusion_entry("flat end mill"),
            _fusion_entry("ball end mill", unit="inches", DC=0.25, LCF=0.75, OAL=2.5, SFDM=0.25,
                          **{"shoulder-length": 0.8}),
            _fusion_entry("bull nose end mill", RE=1.0),
            _fusion_entry("chamfer mill", DC=12.0, TA=45.0, **{"tip-diameter": 0.2}),
            _fusion_entry("drill", SIG=135.0),
            _fusion_entry("turning general"),
            {"type": "holder", "unit": "millimeters", "description": "ER20 test",
             "segments": [{"height": 4, "lower-diameter": 28, "upper-diameter": 34},
                          {"height": 15, "lower-diameter": 34, "upper-diameter": 34}]},
            _fusion_entry("flat end mill", DC=-3.0),
            "not a tool",
        ]}
        result = tl.import_fusion(self._write(data))
        types = [c.type for c in result.cutters]
        self.assertEqual(types, ["flat", "ball", "bull", "vbit", "drill"])
        ball = result.cutters[1]
        self.assertAlmostEqual(ball.diameter, 6.35)
        self.assertAlmostEqual(ball.flute_length, 19.05)
        self.assertEqual(result.cutters[2].corner_radius, 1.0)
        self.assertEqual(result.cutters[3].tip_angle, 90.0)
        self.assertEqual(result.cutters[4].tip_angle, 135.0)
        self.assertEqual(result.cutters[0].vendor, "Acme")
        # Every tool carries the same holder: kept once.
        self.assertEqual(len(result.holders), 1)
        self.assertEqual(result.skipped_count, 3)
        lib = tl.merged(tl.default_library(), result)
        self.assertEqual(len(lib.cutters), len(tl.default_library().cutters) + 5)
        # Importing again adds the bits, not the same holder twice.
        lib2 = tl.merged(lib, tl.import_fusion(self._write(data)))
        self.assertEqual(len(lib2.holders), len(lib.holders))

    def test_tools_zip(self):
        path = self.tmp / "lib.tools"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("tools.json", json.dumps({"data": [_fusion_entry("flat end mill")]}))
        result = tl.import_fusion(path)
        self.assertEqual(len(result.cutters), 1)

    def test_rejects_non_libraries(self):
        for content in ("{", json.dumps([1, 2]), json.dumps({"data": "x"})):
            path = self.tmp / "x.json"
            path.write_text(content, encoding="utf-8")
            with self.assertRaises(tl.LibraryError):
                tl.import_fusion(path)
        path = self.tmp / "empty.tools"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("readme.txt", "no library")
        with self.assertRaises(tl.LibraryError):
            tl.import_fusion(path)

    def test_import_size_limit(self):
        path = self.tmp / "huge.json"
        with open(path, "wb") as handle:
            handle.seek(tl.MAX_IMPORT_BYTES + 1)
            handle.write(b"\0")
        with self.assertRaises(tl.LibraryError):
            tl.import_fusion(path)


class TransparencyTest(unittest.TestCase):
    def test_tool_transparency_is_clamped(self):
        from cnc_ui import viewport_config as vc
        self.assertEqual(vc.tool_opacity(0), 1.0)
        self.assertAlmostEqual(vc.tool_opacity(40), 0.6)
        # Never fully invisible, never more than solid, junk is the default.
        self.assertAlmostEqual(vc.tool_opacity(100), 1.0 - vc.MAX_TOOL_TRANSPARENCY / 100)
        self.assertEqual(vc.tool_opacity(-20), 1.0)
        default = vc.DEFAULT_GLOBALS["tool_transparency"]
        self.assertEqual(default, 25)
        self.assertFalse(vc.DEFAULT_GLOBALS["show_tool_holder"])
        for junk in ("abc", float("nan"), float("inf"), None):
            self.assertEqual(vc.clamp_tool_transparency(junk), default)


class GraphicsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_icons_and_mesh(self):
        from cnc_ui.widgets import tool_graphics, tool_mesh
        lib = tl.default_library()
        for c in lib.cutters:
            self.assertFalse(tool_graphics.cutter_icon(c, 32).isNull())
        for h in lib.holders:
            self.assertFalse(tool_graphics.holder_icon(h, 32).isNull())
        poly = tool_mesh.tool_polydata(tool_mesh.resolved_parts(lib, 0, 6.0))
        self.assertGreater(poly.GetNumberOfCells(), 100)
        # Settings > Tools > Show the holder off: the bit alone.
        parts = [p for p, _o in tool_mesh.resolved_parts(lib, 0, 6.0, show_holder=False)]
        self.assertEqual(parts, ["flute", "shank"])
        self.assertIn("holder", [p for p, _o in tool_mesh.resolved_parts(lib, 0, 6.0)])
        colors = poly.GetCellData().GetScalars()
        self.assertEqual(colors.GetNumberOfComponents(), 3)
        self.assertEqual(colors.GetNumberOfTuples(), poly.GetNumberOfCells())

    def test_views_use_depth_peeling(self):
        """VTK's default translucent pass blends backwards on the Pi
        (higher Tool transparency looked more solid): both 3D views peel."""
        import vtk

        from cnc_ui.widgets import tool_mesh
        renderer, window = vtk.vtkRenderer(), vtk.vtkRenderWindow()
        tool_mesh.use_depth_peeling(renderer, window, smooth_lines=False)
        self.assertTrue(renderer.GetUseDepthPeeling())
        self.assertTrue(window.GetAlphaBitPlanes())
        self.assertEqual(window.GetMultiSamples(), 0)
        # Smooth lines (MSAA) keep depth peeling on.
        tool_mesh.use_depth_peeling(renderer, window, smooth_lines=True)
        self.assertTrue(renderer.GetUseDepthPeeling())
        self.assertEqual(window.GetMultiSamples(), tool_mesh.SMOOTH_LINES_SAMPLES)
        tool_mesh.set_smooth_lines(window, False)
        self.assertEqual(window.GetMultiSamples(), 0)
        root = Path(__file__).resolve().parents[1] / "cnc_ui" / "widgets"
        for view in ("viewport3d.py", "nccam_view.py"):
            self.assertIn("tool_mesh.use_depth_peeling(", (root / view).read_text(), view)

    def test_mesh_is_one_outward_shell(self):
        """No faces hidden inside the tool (they showed through as a
        second tool on the Pi's coarse depth buffer), and every face
        outwards, since the 3D views cull back faces."""
        from collections import Counter

        import numpy as np
        from vtkmodules.util.numpy_support import vtk_to_numpy

        from cnc_ui.widgets import tool_mesh
        lib = tl.default_library()
        for holder in lib.holders + (None,):
            for c in lib.cutters:
                with self.subTest(cutter=c.id, holder=getattr(holder, "id", None)):
                    poly = tool_mesh.tool_polydata(tl.tool_outlines(c, holder, 30.0))
                    pts = vtk_to_numpy(poly.GetPoints().GetData())
                    tris = vtk_to_numpy(poly.GetPolys().GetConnectivityArray()).reshape(-1, 3)
                    p0, p1, p2 = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
                    # Outward faces: positive signed volume.
                    self.assertGreater(np.einsum("ij,ij->i", p0, np.cross(p1, p2)).sum(), 0.0)
                    # Watertight, with no inner lids: each edge in two faces.
                    keys = [tuple(np.round(p, 5)) for p in pts]
                    edges = Counter()
                    for a, b, d in tris:
                        for u, v in ((a, b), (b, d), (d, a)):
                            edges[frozenset((keys[u], keys[v]))] += 1
                    self.assertEqual({n for n in edges.values()}, {2})
                    if holder is not None:
                        # The bit stops where the holder starts.
                        top = max(z for p, o in tl.tool_outlines(c, holder, 30.0) if p == "holder" for _r, z in o)
                        self.assertAlmostEqual(pts[:, 2].max(), top, places=5)


if __name__ == "__main__":
    unittest.main()

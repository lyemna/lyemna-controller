#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Make the sample projects on the Design section's Start page.

    QT_QPA_PLATFORM=offscreen python3 tools/make_project_samples.py [--plugin DIR]

Writes examples/projects/*.lyp:

- mounting_bracket.lyp: classic modelling. A plate sketched on XY with
  four holes (dimensioned), extruded; its corners rounded; a boss
  sketched on the top face and extruded; a bore cut through it.
- mounting_bracket_nodes.lyp: the same part as a node graph. Number
  nodes hold its sizes (an Add node puts the bore's plane at thickness +
  boss height), a Construction node puts a hole at each corner, and the
  sizes are User Data sliders: change one and the part follows.

Both are built with the CAD Kernel plugin's own code (sketch.py,
design_nodes.py, node_view.py), so they are what the plugin would save.
Each gets a preview picture drawn from the kernel's mesh (an iso view,
shaded, with QPainter: no VTK, works offscreen); without the kernel
(--plugin's data folder has none) the samples are written without one.

The files are committed; rerun this only to change them.
"""

import argparse
import importlib
import importlib.machinery
import importlib.util
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "examples" / "projects"
SOURCE = ROOT / "builtin_plugins" / "cad_kernel"
INSTALLED = ROOT / "plugins" / "cad_kernel"       # its data folder holds the kernel


def _plugin_package(folder, package="lyemna_cad_samples"):
    """The plugin's modules as a package (they use relative imports)."""
    spec = importlib.machinery.ModuleSpec(package, None, is_package=True)
    spec.submodule_search_locations = [str(folder)]
    sys.modules[package] = importlib.util.module_from_spec(spec)
    return lambda name: importlib.import_module(f"{package}.{name}")


# -- the parts ----------------------------------------------------------------------


def bracket_model3d(mod):
    sk = mod("sketch")
    xy = sk.plane_basis((0.0, 0.0, 0.0), sk.ORIGIN_PLANES["XY"])
    plate = sk.Sketch(xy)
    rect = plate.add({"kind": "rect", "p1": [-60.0, -40.0], "p2": [60.0, 40.0]})
    for x in (-48.0, 48.0):
        for y in (-28.0, 28.0):
            plate.add({"kind": "circle", "c": [x, y], "r": 4.0})
    for side in (None, "v"):
        plate.add_dimension(sk.dimension_for(plate, rect, side))
    plate.add_dimension(sk.dimension_for(plate, rect + 1))
    features = [sk.extrude_feature(plate, 10.0, "new", name="Plate", body="Plate")]
    # The four vertical corners, each by its middle point (as a tap picks them).
    features.append({"type": "fillet", "size": 8.0, "name": "Corners",
                     "edges": [[x, y, 5.0] for x in (-60.0, 60.0) for y in (-40.0, 40.0)]})
    # The plate's top outline chamfered: the four straight edges and the
    # four rounded corners' arcs, each by its middle point.
    arc = 8.0 * math.sqrt(0.5)
    outline = [[0.0, y, 10.0] for y in (-40.0, 40.0)] + [[x, 0.0, 10.0] for x in (-60.0, 60.0)]
    outline += [[sx * (52.0 + arc), sy * (32.0 + arc), 10.0] for sx in (-1, 1) for sy in (-1, 1)]
    features.append({"type": "chamfer", "size": 1.5, "name": "Edge chamfer", "edges": outline})
    # A small chamfer on each hole's top rim (a circle's middle point is
    # half way round from where it starts: the side towards -X).
    features.append({"type": "chamfer", "size": 0.8, "name": "Hole chamfers",
                     "edges": [[x - 4.0, y, 10.0] for x in (-48.0, 48.0) for y in (-28.0, 28.0)]})
    top = sk.plane_basis((0.0, 0.0, 10.0), (0.0, 0.0, 1.0))
    boss = sk.Sketch(top)
    boss.add({"kind": "circle", "c": [0.0, 0.0], "r": 18.0})
    boss.add_dimension(sk.dimension_for(boss, 0))
    features.append(sk.extrude_feature(boss, 14.0, "join", name="Boss"))
    bore = sk.Sketch(sk.plane_basis((0.0, 0.0, 24.0), (0.0, 0.0, 1.0)))
    bore.add({"kind": "circle", "c": [0.0, 0.0], "r": 8.0})
    bore.add_dimension(sk.dimension_for(bore, 0))
    features.append(sk.extrude_feature(bore, 30.0, "cut", through=True, name="Bore"))
    return features


def bracket_nodes_model3d(mod):
    """The Mounting Bracket again, as a node graph: the same part as
    bracket_model3d, its sizes in Number nodes wired into the shapes."""
    dn = mod("design_nodes")
    nv = mod("node_view")
    doc = dn.DesignNodes()
    for node_id, node_type in (("width", "number"), ("depth", "number"), ("thickness", "number"),
                               ("boss_d", "number"), ("boss_h", "number"), ("bore_d", "number"),
                               ("corner_r", "number"), ("hole_d", "number"),
                               ("edge_c", "number"), ("hole_c", "number"),
                               ("boss_rim", "subtract"), ("boss_wall", "divide"),
                               ("plane", "plane_xy"), ("top", "offset_plane"),
                               ("sketch", "sketch"), ("outline", "rectangle"),
                               ("guide", "rectangle"), ("inset", "construction"), ("hole", "circle"),
                               ("bore_hole", "circle"), ("outline_and_holes", "merge_sketches"),
                               ("plate", "extrude"), ("edge_chamfer", "chamfer"), ("hole_chamfer", "chamfer"),
                               ("boss_sketch", "sketch"), ("boss_ring", "circle"), ("boss", "extrude"),
                               ("part", "part")):
        doc.add_node(node_type, node_id)
    for node_id, label in (("width", "Width"), ("depth", "Depth"), ("thickness", "Thickness"),
                           ("boss_d", "Boss diameter"), ("boss_h", "Boss height"),
                           ("bore_d", "Bore diameter"), ("corner_r", "Corner radius"),
                           ("hole_d", "Hole diameter"), ("edge_c", "Edge chamfer size"),
                           ("hole_c", "Hole chamfer size"), ("boss_wall", "Boss wall"), ("top", "Top face"),
                           ("bore_hole", "Bore"), ("outline_and_holes", "Outline and holes"),
                           ("plate", "Plate"), ("boss_ring", "Boss ring"), ("boss", "Boss"),
                           ("edge_chamfer", "Edge chamfer"), ("hole_chamfer", "Hole chamfers"),
                           ("part", "Mounting bracket")):
        doc.set_label(node_id, label)
    for pin, value in (("width.value", 120.0), ("depth.value", 80.0), ("thickness.value", 10.0),
                       ("boss_d.value", 36.0), ("boss_h.value", 14.0), ("bore_d.value", 16.0),
                       ("boss_wall.b", 2.0),
                       # The outline's corners rounded in the sketch (the
                       # Rectangle's own fillet), before the extrude.
                       ("corner_r.value", 8.0), ("inset.offset", -12.0), ("hole_d.value", 8.0),
                       # Both on the plate's top (its extrude's end): the
                       # outline's edges and the holes' rims apart, each
                       # kept to its own shapes.
                       ("edge_c.value", 1.5), ("edge_chamfer.edges", "end"),
                       ("hole_c.value", 0.8), ("hole_chamfer.edges", "end")):
        doc.set_value(pin, value)
    for a, b in (
            # The plate's outline, its corners rounded by its Rectangle.
            ("plane.plane", "sketch.plane"), ("sketch.sketch", "outline.sketch"),
            ("width.out", "outline.width"), ("depth.out", "outline.height"), ("corner_r.out", "outline.fillet"),
            # In the same sketch, a hole 12 mm in from each corner (a guide
            # rectangle made construction, inset, a circle at its corners)
            # and the bore in the middle.
            ("sketch.sketch", "guide.sketch"),
            ("width.out", "guide.width"), ("depth.out", "guide.height"),
            ("guide.result", "inset.sketch"), ("inset.result", "hole.sketch"),
            ("inset.points", "hole.points"), ("hole_d.out", "hole.diameter"),
            ("sketch.sketch", "bore_hole.sketch"), ("bore_d.out", "bore_hole.diameter"),
            # The branches merged: one extrude makes the plate with its holes.
            ("outline.result", "outline_and_holes.sketch"), ("hole.result", "outline_and_holes.sketch"),
            ("bore_hole.result", "outline_and_holes.sketch"),
            ("outline_and_holes.result", "plate.sketch"), ("thickness.out", "plate.distance"),
            ("edge_c.out", "edge_chamfer.distance"), ("hole_c.out", "hole_chamfer.distance"),
            ("plate.body", "edge_chamfer.body"), ("outline.result", "edge_chamfer.shapes"),
            ("edge_chamfer.result", "hole_chamfer.body"), ("hole.result", "hole_chamfer.shapes"),
            # The boss: a ring (inside the boss circle: its ring
            # (bore − boss) / 2, below 0) on the top face, a body of its own.
            ("plane.plane", "top.plane"), ("thickness.out", "top.distance"),
            ("top.result", "boss_sketch.plane"), ("boss_sketch.sketch", "boss_ring.sketch"),
            ("boss_d.out", "boss_ring.diameter"), ("bore_d.out", "boss_rim.a"), ("boss_d.out", "boss_rim.b"),
            ("boss_rim.result", "boss_wall.a"), ("boss_wall.result", "boss_ring.ring"),
            ("boss_ring.result", "boss.sketch"), ("boss_h.out", "boss.distance"),
            # The plate and the boss into the Part: one body.
            ("hole_chamfer.result", "part.body"), ("boss.body", "part.body")):
        doc.connect(a, b)
    # The User Data cards, all in the first column.
    columns = (("width", "depth", "thickness", "corner_r", "hole_d", "edge_c", "hole_c", "boss_d", "boss_h",
                "bore_d"),
               ("plane", "boss_rim"), ("sketch", "top", "boss_wall"),
               ("outline", "guide", "bore_hole", "boss_sketch"),
               ("inset", "boss_ring"), ("hole", "boss"), ("outline_and_holes",), ("plate",),
               ("edge_chamfer",), ("hole_chamfer",), ("part",))
    positions = {}
    for c, column in enumerate(columns):
        for r, node_id in enumerate(column):
            positions[node_id] = (40.0 + c * 260.0, 40.0 + r * (90.0 if c == 0 else 220.0))
    # The sizes as User Data sliders: changed from the User Data tab
    # without opening the graph.
    ud = mod("user_data")
    user_data = [ud.check_control(doc, {"pin": f"{node}.{short}", "kind": "slider", "label": label,
                                        "min": low, "max": high, "step": step,
                                        "group": group, "color": color})
                 for node, short, label, low, high, step, group, color in (
                     ("width", "value", "Width", 60.0, 300.0, 1.0, "Plate", 0),
                     ("depth", "value", "Depth", 40.0, 200.0, 1.0, "Plate", 0),
                     ("thickness", "value", "Thickness", 4.0, 30.0, 0.5, "Plate", 0),
                     ("corner_r", "value", "Corner radius", 1.0, 15.0, 0.5, "Plate", 0),
                     ("hole_d", "value", "Hole diameter", 3.0, 14.0, 0.5, "Holes", 3),
                     ("hole_c", "value", "Hole chamfer", 0.2, 2.0, 0.1, "Holes", 3),
                     ("edge_c", "value", "Edge chamfer", 0.2, 4.0, 0.1, "Plate", 0),
                     ("boss_d", "value", "Boss diameter", 20.0, 60.0, 1.0, "Boss", 4),
                     ("boss_h", "value", "Boss height", 2.0, 40.0, 1.0, "Boss", 4),
                     ("bore_d", "value", "Bore diameter", 4.0, 30.0, 0.5, "Boss", 4))]
    model3d, error = nv.part_model3d(doc, positions, [], user_data=user_data)
    if error:
        raise SystemExit(f"The node graph doesn't compile: {error}")
    return model3d


# -- preview pictures ---------------------------------------------------------------------


def render_mesh(points, triangles, edges, size, part_color, edge_color, background, supersample=3):
    """An iso view of the mesh (QImage of `size`): shaded faces through a
    depth buffer (numpy), the kernel's edges where nothing is in front of
    them, drawn `supersample` times larger and scaled down (smooth edges)."""
    import numpy as np
    from PySide6.QtCore import QPointF, QSize, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen

    eye = np.array([1.0, -1.35, 1.05])
    eye /= np.linalg.norm(eye)
    right = np.cross(-eye, np.array([0.0, 0.0, 1.0]))
    right /= np.linalg.norm(right)
    top = np.cross(right, -eye)

    def to_screen(p):
        return np.stack([p @ right, -(p @ top)], axis=-1)

    w, h = size[0] * supersample, size[1] * supersample
    screen = to_screen(points)
    low, high = screen.min(axis=0), screen.max(axis=0)
    scale = 0.84 * min(w / max(high[0] - low[0], 1e-6), h / max(high[1] - low[1], 1e-6))
    offset = np.array([w, h]) / 2 - (low + high) / 2 * scale
    xy = screen * scale + offset
    depth = points @ eye                    # larger: nearer the eye

    tri = points[triangles]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    lengths[lengths == 0] = 1.0
    normals /= lengths[:, None]
    light = eye + np.array([-0.35, 0.1, 0.5])
    light /= np.linalg.norm(light)
    shade = 0.42 + 0.58 * np.abs(normals @ light)

    zbuf = np.full((h, w), -np.inf)
    lit = np.zeros((h, w))
    for i, (a, b, c) in enumerate(triangles):
        (x0, y0), (x1, y1), (x2, y2) = xy[a], xy[b], xy[c]
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue
        left, right_ = max(int(min(x0, x1, x2)), 0), min(int(max(x0, x1, x2)) + 1, w - 1)
        upper, lower = max(int(min(y0, y1, y2)), 0), min(int(max(y0, y1, y2)) + 1, h - 1)
        if left > right_ or upper > lower:
            continue
        px, py = np.meshgrid(np.arange(left, right_ + 1) + 0.5, np.arange(upper, lower + 1) + 0.5)
        w0 = ((x1 - px) * (y2 - py) - (x2 - px) * (y1 - py)) / area
        w1 = ((x2 - px) * (y0 - py) - (x0 - px) * (y2 - py)) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        z = w0 * depth[a] + w1 * depth[b] + w2 * depth[c]
        region = zbuf[upper:lower + 1, left:right_ + 1]
        nearer = inside & (z > region)
        region[nearer] = z[nearer]
        lit[upper:lower + 1, left:right_ + 1][nearer] = shade[i]

    base = QColor(part_color)
    back = QColor(background)
    rgb = np.empty((h, w, 3), dtype=np.uint8)
    covered = np.isfinite(zbuf)
    for k, (part, bg) in enumerate(((base.red(), back.red()), (base.green(), back.green()),
                                     (base.blue(), back.blue()))):
        rgb[..., k] = np.where(covered, np.clip(part * lit, 0, 255), bg).astype(np.uint8)
    image = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()

    # An edge piece shows where the depth buffer has nothing nearer than
    # it (with a little slack: it lies on the faces it bounds).
    slack = float(depth.max() - depth.min()) * 0.004
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(edge_color), 1.2 * supersample, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for line in edges:
        if len(line) < 2:
            continue
        p = to_screen(line) * scale + offset
        d = line @ eye
        for a in range(len(line) - 1):
            steps = max(2, int(np.hypot(*(p[a + 1] - p[a])) / supersample))
            t = np.linspace(0.0, 1.0, steps)
            sx = p[a][0] + (p[a + 1][0] - p[a][0]) * t
            sy = p[a][1] + (p[a + 1][1] - p[a][1]) * t
            sz = d[a] + (d[a + 1] - d[a]) * t
            ix, iy = np.clip(sx.astype(int), 0, w - 1), np.clip(sy.astype(int), 0, h - 1)
            shown = sz >= zbuf[iy, ix] - slack
            for j in range(steps - 1):
                if shown[j] and shown[j + 1]:
                    painter.drawLine(QPointF(sx[j], sy[j]), QPointF(sx[j + 1], sy[j + 1]))
    painter.end()
    return image.scaled(QSize(*size), Qt.KeepAspectRatio, Qt.SmoothTransformation)


def preview(kernel_mod, design_dict, size):
    from cnc_ui import theme
    client = kernel_mod("client")
    kernel = client.CadKernel()
    if not kernel.available():
        return None
    try:
        reply = kernel.build(design_dict, mesh=True, name=design_dict.get("name", "part"))
        points, triangles, edges = client.decode_mesh(reply)
    finally:
        kernel.close()
    image = render_mesh(points, triangles, edges, size, theme.NCCAM_PART_COLOR, theme.CAD_EDGE_COLOR,
                        theme.PALETTES["Blue"].app_bg if "Blue" in theme.PALETTES else theme.APP_BG)
    from cnc_ui.widgets.project_controller import png_bytes
    return png_bytes(image)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--plugin", type=Path, default=INSTALLED,
                        help="an installed CAD Kernel plugin folder (its data folder has the kernel)")
    args = parser.parse_args()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv[:1])
    from cnc_ui import project as pj
    from cnc_ui.nccam import design as d

    mod = _plugin_package(SOURCE)
    kernel_mod = _plugin_package(args.plugin, "lyemna_cad_kernel_client") if args.plugin.is_dir() else None
    OUT.mkdir(parents=True, exist_ok=True)
    samples = (
        ("mounting_bracket", "Mounting Bracket",
         "Classic modelling: a sketched plate with holes, rounded corners, a boss and a bore",
         bracket_model3d(mod)),
        ("mounting_bracket_nodes", "Mounting Bracket (Nodes)",
         "Nodes: the same bracket as a graph; width, depth, thickness, boss and bore sizes drive it",
         bracket_nodes_model3d(mod)),
    )
    for stem, name, description, model3d in samples:
        design = d.from_dict(d.to_dict(d.Design(name=name, model3d=model3d, base3d="empty")))
        project = pj.Project(name=name, design=design, view="3d", description=description)
        picture = preview(kernel_mod, d.to_dict(design), pj.THUMBNAIL_SIZE) if kernel_mod else None
        if picture:
            project.thumbnail = picture
        else:
            print(f"{stem}: no CAD kernel in {args.plugin}: written without a preview picture")
        # No save time: a sample is a template, not someone's work (and
        # rerunning this changes nothing when the parts don't).
        path = pj.save(project, OUT / f"{stem}{pj.EXTENSION}", stamp=False)
        print(f"{path.relative_to(ROOT)}: {pj.modeling(project)}, {len(model3d)} 3D features, "
              f"preview {len(project.thumbnail)} bytes")


if __name__ == "__main__":
    main()

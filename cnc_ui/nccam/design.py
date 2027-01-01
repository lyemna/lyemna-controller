# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A part drawn on the controller (the part designer), and its file.

A design is a plate (width x depth x thickness, mm) and an ordered list of
features. Each feature is a shape seen from the top plus what it does:

- outline: the part's outer shape (instead of the plate's rectangle)
- pocket: material removed down to `depth` below the top
- through: an opening
- hole: a circle, `depth` deep, or through
- island: material back up to `depth` below the top (0 = the top)

A feature can be repeated by a pattern (linear or circular) and mirrored
left-right and/or front-back about the plate's centre.

`model3d` is the 3D features a plugin adds on top of this 2D part (the CAD
Kernel plugin's sketches, extrudes, fillets...), in order. The app keeps
them with the design (file, undo / redo) but doesn't interpret them: they
are checked here as plain JSON within limits (check_model3d), and the
plugin's kernel checks what they mean. ncCam's Send works from the 2D
features only, so the page refuses it while model3d isn't empty.

`base3d` is what the 3D part starts from: "empty" (the origin planes only;
new designs) or "design" (this 2D part; files made before it existed).

The plate's front-left bottom corner is (0, 0, 0); X to the right, Y to the
back, Z up; the top is at Z = thickness. Same as ncCam's part frame.

A design file (.lyd, JSON) is untrusted input: `from_dict` checks the
version, every type and every number, and the limits below, and raises
DesignError (a message for the operator) instead of building anything
half-valid. Files are written atomically.
"""

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

FILE_VERSION = 1
EXTENSION = ".lyd"
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FEATURES = 2000
MAX_POINTS = 100
MAX_COPIES = 500
MIN_SIZE = 0.01
MAX_SIZE = 5000.0
MAX_NAME = 80
# model3d: plain JSON, within these limits.
MAX_3D_FEATURES = 500
MAX_3D_BYTES = 1024 * 1024
MAX_3D_DEPTH = 8
MAX_3D_TEXT = 200
BASES_3D = ("empty", "design")

FEATURE_KINDS = ("outline", "pocket", "through", "hole", "island")
SHAPE_KINDS = ("rect", "circle", "slot", "polygon", "polyline")
# What each shape needs, with its limits: (name, minimum, maximum).
_SHAPE_FIELDS = {
    "rect": (("cx", -MAX_SIZE, MAX_SIZE), ("cy", -MAX_SIZE, MAX_SIZE),
             ("width", MIN_SIZE, MAX_SIZE), ("depth", MIN_SIZE, MAX_SIZE),
             ("radius", 0.0, MAX_SIZE), ("angle", -360.0, 360.0)),
    "circle": (("cx", -MAX_SIZE, MAX_SIZE), ("cy", -MAX_SIZE, MAX_SIZE),
               ("diameter", MIN_SIZE, MAX_SIZE)),
    "slot": (("x1", -MAX_SIZE, MAX_SIZE), ("y1", -MAX_SIZE, MAX_SIZE),
             ("x2", -MAX_SIZE, MAX_SIZE), ("y2", -MAX_SIZE, MAX_SIZE),
             ("width", MIN_SIZE, MAX_SIZE)),
    "polygon": (("cx", -MAX_SIZE, MAX_SIZE), ("cy", -MAX_SIZE, MAX_SIZE),
                ("sides", 3, 64), ("size", MIN_SIZE, MAX_SIZE), ("angle", -360.0, 360.0)),
}


class DesignError(ValueError):
    """The design can't be used; the message is fit to show the operator."""


@dataclass
class Plate:
    width: float = 200.0
    depth: float = 100.0
    thickness: float = 10.0


@dataclass
class Shape:
    kind: str
    # Numbers by name (see _SHAPE_FIELDS); a polyline has "points":
    # [[x, y, bulge], ...] closed, bulge = tan(arc angle / 4) to the next.
    params: dict


@dataclass
class Pattern:
    kind: str           # "linear" or "circular"
    count: int = 2
    spacing: float = 10.0   # linear: between copies (mm)
    angle: float = 0.0      # linear: direction; circular: total sweep (deg)
    cx: float = 0.0         # circular: centre
    cy: float = 0.0


@dataclass
class Feature:
    kind: str
    shape: Shape
    depth: float = 0.0      # pocket, hole (not through), island
    through: bool = False   # hole
    name: str = ""
    hidden: bool = False
    pattern: Pattern = None
    mirror_x: bool = False  # left-right, about the plate's centre
    mirror_y: bool = False  # front-back


@dataclass
class Design:
    name: str = "part"
    plate: Plate = field(default_factory=Plate)
    features: list = field(default_factory=list)
    model3d: list = field(default_factory=list)   # a plugin's 3D features (JSON)
    base3d: str = "empty"                         # the 3D part starts "empty" or from the 2D "design"

    def copy(self):
        return from_dict(to_dict(self))


# -- validation ---------------------------------------------------------------


def _number(value, what, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DesignError(f"{what} must be a number.")
    value = float(value)
    if not math.isfinite(value) or value < low or value > high:
        raise DesignError(f"{what} must be between {low:g} and {high:g}.")
    return value


def _text(value, what, limit=MAX_NAME):
    if not isinstance(value, str):
        raise DesignError(f"{what} must be text.")
    if len(value) > limit or any(ord(c) < 32 for c in value):
        raise DesignError(f"{what} is too long or has control characters.")
    return value


def _segments_cross(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return (o1 * o2 < 0) and (o3 * o4 < 0)


def _check_polyline(points, what):
    if not isinstance(points, list) or not 3 <= len(points) <= MAX_POINTS:
        raise DesignError(f"{what}: a polyline needs 3 to {MAX_POINTS} points.")
    out = []
    for i, p in enumerate(points):
        if not isinstance(p, (list, tuple)) or len(p) not in (2, 3):
            raise DesignError(f"{what}: point {i + 1} must be [x, y] or [x, y, bulge].")
        x = _number(p[0], f"{what}: point {i + 1} X", -MAX_SIZE, MAX_SIZE)
        y = _number(p[1], f"{what}: point {i + 1} Y", -MAX_SIZE, MAX_SIZE)
        bulge = _number(p[2], f"{what}: point {i + 1} arc", -10.0, 10.0) if len(p) == 3 else 0.0
        out.append([x, y, bulge])
    n = len(out)
    for i in range(n):
        if math.hypot(out[i][0] - out[(i + 1) % n][0], out[i][1] - out[(i + 1) % n][1]) < 1e-6:
            raise DesignError(f"{what}: two points in a row are the same.")
    for i in range(n):
        a, b = out[i][:2], out[(i + 1) % n][:2]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue  # neighbours through the closing segment
            if _segments_cross(a, b, out[j][:2], out[(j + 1) % n][:2]):
                raise DesignError(f"{what}: the outline crosses itself.")
    return out


def _check_shape(data, what):
    if not isinstance(data, dict):
        raise DesignError(f"{what}: the shape is missing.")
    kind = data.get("kind")
    if kind not in SHAPE_KINDS:
        raise DesignError(f"{what}: unknown shape {kind!r}.")
    params = {}
    if kind == "polyline":
        params["points"] = _check_polyline(data.get("points"), what)
    else:
        for name, low, high in _SHAPE_FIELDS[kind]:
            default = {"radius": 0.0, "angle": 0.0}.get(name)
            value = data.get(name, default)
            if value is None:
                raise DesignError(f"{what}: {name} is missing.")
            params[name] = _number(value, f"{what}: {name}", low, high)
        if kind == "polygon":
            params["sides"] = int(round(params["sides"]))
        if kind == "rect" and params["radius"] > min(params["width"], params["depth"]) / 2 + 1e-9:
            raise DesignError(f"{what}: the corner radius is more than half the rectangle.")
        if kind == "slot" and math.hypot(params["x2"] - params["x1"], params["y2"] - params["y1"]) < 1e-6:
            raise DesignError(f"{what}: a slot's two centres must differ.")
    return Shape(kind, params)


def _check_pattern(data, what):
    if data is None:
        return None
    if not isinstance(data, dict) or data.get("kind") not in ("linear", "circular"):
        raise DesignError(f"{what}: unknown pattern.")
    count = data.get("count", 2)
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COPIES:
        raise DesignError(f"{what}: pattern count must be 1 to {MAX_COPIES}.")
    return Pattern(
        data["kind"], count,
        _number(data.get("spacing", 10.0), f"{what}: spacing", -MAX_SIZE, MAX_SIZE),
        _number(data.get("angle", 0.0), f"{what}: angle", -360.0, 360.0),
        _number(data.get("cx", 0.0), f"{what}: centre X", -MAX_SIZE, MAX_SIZE),
        _number(data.get("cy", 0.0), f"{what}: centre Y", -MAX_SIZE, MAX_SIZE),
    )


def _check_feature(data, index, thickness):
    what = f"Feature {index + 1}"
    if not isinstance(data, dict):
        raise DesignError(f"{what} is not valid.")
    kind = data.get("kind")
    if kind not in FEATURE_KINDS:
        raise DesignError(f"{what}: unknown feature {kind!r}.")
    shape = _check_shape(data.get("shape"), what)
    if kind == "hole" and shape.kind != "circle":
        raise DesignError(f"{what}: a hole is a circle.")
    through = data.get("through", False)
    if not isinstance(through, bool):
        raise DesignError(f"{what}: through must be true or false.")
    depth = 0.0
    if kind in ("pocket", "island") or (kind == "hole" and not through):
        low = 0.0 if kind == "island" else MIN_SIZE
        depth = _number(data.get("depth", 0.0), f"{what}: depth", low, thickness)
        if kind != "island" and depth >= thickness - 1e-9:
            raise DesignError(f"{what}: as deep as the plate - use a through cut.")
    flags = {}
    for name in ("hidden", "mirror_x", "mirror_y"):
        value = data.get(name, False)
        if not isinstance(value, bool):
            raise DesignError(f"{what}: {name} must be true or false.")
        flags[name] = value
    return Feature(kind, shape, depth, through and kind == "hole",
                   _text(data.get("name", ""), f"{what}: name"),
                   flags["hidden"], _check_pattern(data.get("pattern"), what),
                   flags["mirror_x"], flags["mirror_y"])


def check_model3d(value):
    """`value` as a list of 3D features (dicts) of plain JSON - objects with
    text keys, lists, finite numbers, short text, true/false/null - within
    the limits; DesignError otherwise. Returns a deep copy."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_3D_FEATURES:
        raise DesignError(f"The 3D features must be a list of at most {MAX_3D_FEATURES}.")

    def clean(item, depth):
        if depth > MAX_3D_DEPTH:
            raise DesignError("A 3D feature is nested too deeply.")
        if item is None or isinstance(item, bool):
            return item
        if isinstance(item, (int, float)):
            if not math.isfinite(item) or abs(item) > 1e9:
                raise DesignError("A 3D feature has a number out of range.")
            return item
        if isinstance(item, str):
            if len(item) > MAX_3D_TEXT or any(ord(c) < 32 for c in item):
                raise DesignError("A 3D feature has text that is too long or has control characters.")
            return item
        if isinstance(item, list):
            return [clean(x, depth + 1) for x in item]
        if isinstance(item, dict):
            if not all(isinstance(k, str) and 0 < len(k) <= 40 for k in item):
                raise DesignError("A 3D feature has a bad key.")
            return {k: clean(v, depth + 1) for k, v in item.items()}
        raise DesignError("A 3D feature has a value that isn't JSON.")

    out = []
    for feature in value:
        if not isinstance(feature, dict) or not isinstance(feature.get("type"), str):
            raise DesignError("Each 3D feature is an object with a type.")
        out.append(clean(feature, 1))
    if len(json.dumps(out)) > MAX_3D_BYTES:
        raise DesignError("The 3D features are too large.")
    return out


def from_dict(data):
    """A Design from its JSON data, fully checked."""
    if not isinstance(data, dict):
        raise DesignError("This is not a part design.")
    if data.get("format") != "lyemna-design":
        raise DesignError("This is not a Lyemna part design.")
    version = data.get("version")
    if version != FILE_VERSION:
        raise DesignError(f"Design version {version!r} is not supported (expected {FILE_VERSION}).")
    plate = data.get("plate")
    if not isinstance(plate, dict):
        raise DesignError("The plate is missing.")
    p = Plate(
        _number(plate.get("width"), "Plate width", MIN_SIZE, MAX_SIZE),
        _number(plate.get("depth"), "Plate depth", MIN_SIZE, MAX_SIZE),
        _number(plate.get("thickness"), "Plate thickness", MIN_SIZE, MAX_SIZE),
    )
    features = data.get("features", [])
    if not isinstance(features, list) or len(features) > MAX_FEATURES:
        raise DesignError(f"A design has at most {MAX_FEATURES} features.")
    checked = [_check_feature(f, i, p.thickness) for i, f in enumerate(features)]
    copies = sum((f.pattern.count if f.pattern else 1) * (2 if f.mirror_x else 1) * (2 if f.mirror_y else 1)
                 for f in checked)
    if copies > MAX_COPIES * 4:
        raise DesignError("The patterns make too many copies.")
    base3d = data.get("base3d", "design")  # older files: the 2D part was the base
    if base3d not in BASES_3D:
        raise DesignError(f"The 3D start must be one of {', '.join(BASES_3D)}.")
    return Design(_text(data.get("name", "part"), "Design name") or "part", p, checked,
                  check_model3d(data.get("model3d")), base3d)


def to_dict(design):
    def shape(s):
        out = {"kind": s.kind}
        out.update({k: (v if k != "points" else [list(p) for p in v]) for k, v in s.params.items()})
        return out

    features = []
    for f in design.features:
        item = {"kind": f.kind, "shape": shape(f.shape), "name": f.name}
        if f.kind in ("pocket", "island") or (f.kind == "hole" and not f.through):
            item["depth"] = f.depth
        if f.kind == "hole":
            item["through"] = f.through
        for flag in ("hidden", "mirror_x", "mirror_y"):
            if getattr(f, flag):
                item[flag] = True
        if f.pattern is not None:
            item["pattern"] = vars(f.pattern).copy()
        features.append(item)
    out = {
        "format": "lyemna-design", "version": FILE_VERSION, "name": design.name,
        "plate": vars(design.plate).copy(), "features": features,
    }
    if design.model3d:  # a 2D-only design's file stays as it was
        out["model3d"] = json.loads(json.dumps(design.model3d))
    if design.base3d != "design":
        out["base3d"] = design.base3d
    return out


def load(path):
    path = Path(path)
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise DesignError(f"{path.name} is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise DesignError(f"Can't open {path.name}: {exc.strerror or exc}.") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise DesignError(f"{path.name} is not a readable design file.") from None
    return from_dict(data)


def save(design, path):
    """Write the design atomically (a temporary file, then a rename)."""
    path = Path(path)
    from_dict(to_dict(design))  # never write a design that wouldn't load back
    text = json.dumps(to_dict(design), indent=1)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return path


def default_design_root():
    """design_files next to the ini, beside step_files and nc_files."""
    return Path.cwd() / "design_files"


def new_feature(kind, shape_kind, plate):
    """A feature with a sensible shape in the middle of the plate."""
    cx, cy = plate.width / 2, plate.depth / 2
    size = max(MIN_SIZE, min(plate.width, plate.depth) / 4)
    shapes = {
        "rect": {"cx": cx, "cy": cy, "width": size * 2, "depth": size, "radius": 0.0, "angle": 0.0},
        "circle": {"cx": cx, "cy": cy, "diameter": size if kind != "hole" else min(6.0, size)},
        "slot": {"x1": cx - size, "y1": cy, "x2": cx + size, "y2": cy, "width": size / 2},
        "polygon": {"cx": cx, "cy": cy, "sides": 6, "size": size, "angle": 0.0},
        "polyline": {"points": [[cx - size, cy - size / 2, 0.0], [cx + size, cy - size / 2, 0.0],
                                [cx, cy + size / 2, 0.0]]},
    }
    if kind == "hole":
        shape_kind = "circle"
    if kind == "outline":
        shapes["rect"] = {"cx": cx, "cy": cy, "width": plate.width, "depth": plate.depth,
                          "radius": 0.0, "angle": 0.0}
    depth = {"pocket": min(3.0, plate.thickness / 2), "hole": min(5.0, plate.thickness / 2)}.get(kind, 0.0)
    return Feature(kind, Shape(shape_kind, dict(shapes[shape_kind])), depth, False)

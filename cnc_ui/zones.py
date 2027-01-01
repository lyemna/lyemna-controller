# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Zones: areas of the table the tool must never enter (a vise, the tool
length sensor, the ATC rack, a rotary axis, clamps, any keepout).

A zone is a box in machine coordinates of the tool tip: X and Y ranges,
and a top Z (None = full height: the spindle may not pass over it at any
height). Everything below the top counts, down to the table. Each zone
also grows by the clearance (and, when moving, by the tool radius).

What uses them:
- the 3D view checks a loaded program against every enabled zone, marks
  the moves that hit one and blocks Play (zone_hits);
- zone_guard.py stops jogs at a zone's edge (jog_limit);
- the Zones page and its map edit them; the 3D view draws them, with a
  built-in or loaded model.

No Qt here, so it can be tested. The UI is not a safety device: a jog with
the MPG pendant or an MDI move is not checked, and E-stop stays hard-wired.
"""

import json
import math
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, fields, replace
from pathlib import Path

import numpy as np

SETTINGS_FILE = "zones_settings.json"
MODELS_DIR = "zone_models"
MODEL_EXTENSIONS = (".stl",)          # what a zone stores and the 3D view loads
STEP_EXTENSIONS = (".step", ".stp")   # converted to STL when loaded
IMPORT_EXTENSIONS = MODEL_EXTENSIONS + STEP_EXTENSIONS
MODEL_MAX_BYTES = 50 * 1024 * 1024
MAX_ZONES = 32
MAX_NAME = 32
MAX_CLEARANCE = 100.0

# kind -> (label, default footprint (x, y) mm, built-in model height mm)
KINDS = {
    "vise": ("Vise", (590.0, 152.0), 170.0),   # a 6" machine vise (Haas HMV-6F-08)
    "tls": ("TLS", (50.0, 50.0), 70.0),
    "atc": ("ATC", (60.0, 500.0), 120.0),
    "rotary": ("Rotary", (300.0, 160.0), 160.0),
    "clamp": ("Clamp", (40.0, 80.0), 35.0),
    "keepout": ("Keepout", (100.0, 100.0), 0.0),
}
MODEL_NONE = "none"
MODEL_BUILTIN = "builtin"
# Room kept around the ATC pockets and the TLS sensor when a zone is fitted
# to them: a pocket's fork or the sensor housing is wider than its centre.
FIT_MARGIN = {"atc": 35.0, "tls": 25.0}

# Standard machine vises (jaw width in inches): key -> (label, length
# along the screw with the handle, jaw width, height, jaw height). The
# zone is as wide as the jaws: the base's bolt-down flanges, wider than
# the jaws on a real vise, sit low and under the clamps (their own Clamp
# zones), so they don't widen what the tool keeps out of at jaw height.
# 5": the common 125 mm jaw vise (394 long, 114 high, 125 x 40 jaws);
# 6": the Haas HMV-6F-08 the built-in model was drawn after; 4": its
# smaller sibling. Any value can be changed afterwards (custom vise).
VISE_SIZES = {
    "4in": ('4"', 330.0, 100.0, 100.0, 32.0),
    "5in": ('5"', 394.0, 125.0, 114.0, 40.0),
    "6in": ('6"', 590.0, 152.0, 170.0, 44.0),
}
DEFAULT_VISE_SIZE = "6in"
# Where the parts sit along the vise, as fractions of its length from the
# handle end (the same proportions as the drawn model): the handle, then
# the body; the movable jaw (block + plate); the fixed jaw at the far end.
VISE_HANDLE = 0.08
VISE_MOVING_JAW = 0.27
VISE_FIXED_JAW = 0.20
# The widest opening the jaws reach, as a fraction of the length.
VISE_MAX_OPENING = 1.0 - VISE_HANDLE - VISE_MOVING_JAW - VISE_FIXED_JAW
# Parallels: two ground bars standing against the jaw faces that the
# stock sits on. Their thickness along the vise (a common set's).
PARALLEL_THICKNESS = 6.0

_NAME = re.compile(r"^[\w .,()+#/-]{1,%d}$" % MAX_NAME)
_MODEL_FILE = re.compile(r"^[\w .()+-]{1,96}\.stl$", re.IGNORECASE)


@dataclass(frozen=True)
class Zone:
    name: str
    kind: str = "keepout"
    x_min: float = 0.0
    x_max: float = 100.0
    y_min: float = 0.0
    y_max: float = 100.0
    z_top: float = None
    enabled: bool = True
    model: str = MODEL_BUILTIN
    # 3D view only: the footprint on the grid, without box or model.
    footprint_only: bool = False
    # 3D view only: shown there at all.
    visible: bool = True
    # Vise only (see vise_layout): the gap between the jaws (0 = closed:
    # the whole zone is protected, as for any zone), the jaws' height and
    # the vise's height (its top is z_top). The jaws are as wide as the
    # zone across the vise.
    vise_opening: float = 0.0
    vise_jaw_height: float = 44.0
    vise_height: float = 170.0
    # The vise's base stands on the machine base (the table): its z_top is
    # worked out as the table's Z + vise_height whenever the travel is
    # known (on_table). Off once a top Z is measured or typed (a vise on a
    # riser plate, a table higher than the lowest Z).
    vise_on_table: bool = True
    # Parallels on the jaw floor, against both jaws (see parallel_rects):
    # the stock sits on them. Kept out of like the jaws.
    vise_parallels: bool = False
    vise_parallel_height: float = 0.0
    # A stock held in the vise (see stock_box): shown in the 3D view, and
    # jogs stop at it. Programs may cut it, so they are not checked
    # against it. Width across the jaws (0 = the jaw width) and its
    # height; it sits on the parallels (on the jaw floor without), and
    # along the vise it fills the opening.
    vise_stock: bool = False
    vise_stock_width: float = 0.0
    vise_stock_height: float = 0.0

    @property
    def label(self):
        return KINDS[self.kind][0]

    @property
    def width(self):
        return self.x_max - self.x_min

    @property
    def depth(self):
        return self.y_max - self.y_min

    def validated(self):
        if not isinstance(self.name, str) or not self.name.strip() or not _NAME.match(self.name.strip()):
            raise ValueError(
                f"Zone name: 1 to {MAX_NAME} letters, digits, spaces or . , ( ) + # / -"
            )
        if self.kind not in KINDS:
            raise ValueError(f"{self.name}: unknown zone type {self.kind!r}.")
        for key in ("x_min", "x_max", "y_min", "y_max") + (("z_top",) if self.z_top is not None else ()):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{self.name}: {key} must be a number.")
            if abs(value) > 100000:
                raise ValueError(f"{self.name}: {key} is out of range.")
        if self.x_max - self.x_min < 1.0 or self.y_max - self.y_min < 1.0:
            raise ValueError(f"{self.name}: X and Y \"to\" must be at least 1 mm past \"from\".")
        if not all(isinstance(v, bool) for v in (self.enabled, self.footprint_only, self.visible)):
            raise ValueError(f"{self.name}: on/off, grid and 3D must be on or off.")
        if self.model not in (MODEL_NONE, MODEL_BUILTIN) and not _MODEL_FILE.match(str(self.model)):
            raise ValueError(f"{self.name}: model must be none, built-in or an .stl file name.")
        if self.kind == "vise":
            self._validate_vise()
        return self

    def _validate_vise(self):
        for key in ("vise_opening", "vise_jaw_height", "vise_height"):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{self.name}: {key} must be a number.")
        length = max(self.width, self.depth)
        if not 20.0 <= self.vise_height <= 1000.0:
            raise ValueError(f"{self.name}: the vise height must be 20 to 1000 mm.")
        if not 5.0 <= self.vise_jaw_height <= self.vise_height:
            raise ValueError(f"{self.name}: the jaw height must be 5 mm to the vise height.")
        widest = VISE_MAX_OPENING * length
        if not 0.0 <= self.vise_opening <= widest:
            raise ValueError(f"{self.name}: the opening must be 0 to {widest:.0f} mm for this vise length.")
        if self.vise_opening > 0 and self.z_top is None:
            raise ValueError(f"{self.name}: a vise with an opening needs a top Z (not full height).")
        for key in ("vise_stock_width", "vise_stock_height", "vise_parallel_height"):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{self.name}: {key} must be a number.")
        if not all(isinstance(v, bool) for v in (self.vise_stock, self.vise_parallels, self.vise_on_table)):
            raise ValueError(f"{self.name}: stock and parallels must be on or off.")
        if self.vise_parallels:
            if self.vise_opening <= 2 * PARALLEL_THICKNESS:
                raise ValueError(f"{self.name}: open the jaws (Opening, over "
                                 f"{2 * PARALLEL_THICKNESS:.0f} mm) before adding parallels.")
            # Lower than the jaws, or the stock on them is not clamped.
            if not 1.0 <= self.vise_parallel_height < self.vise_jaw_height:
                raise ValueError(f"{self.name}: the parallels must be 1 mm high to lower than "
                                 f"the jaws ({self.vise_jaw_height:g} mm).")
        if self.vise_stock:
            if self.vise_opening <= 0:
                raise ValueError(f"{self.name}: open the jaws (Opening) before adding a stock.")
            if not 0.1 <= self.vise_stock_height <= 1000.0:
                raise ValueError(f"{self.name}: the stock height must be 0.1 to 1000 mm.")
            if not (self.vise_stock_width == 0 or 1.0 <= self.vise_stock_width <= 10000.0):
                raise ValueError(f"{self.name}: the stock width must be 1 to 10000 mm (0 = the jaw width).")


@dataclass(frozen=True)
class ZoneSettings:
    zones: tuple = ()
    clearance: float = 5.0  # mm kept from every zone, on top of the tool radius

    def validated(self, limits=None):
        if isinstance(self.clearance, bool) or not isinstance(self.clearance, (int, float)) \
                or not math.isfinite(self.clearance) or not 0 <= self.clearance <= MAX_CLEARANCE:
            raise ValueError(f"Clearance must be between 0 and {MAX_CLEARANCE:g} mm.")
        if len(self.zones) > MAX_ZONES:
            raise ValueError(f"At most {MAX_ZONES} zones.")
        names = set()
        for zone in self.zones:
            zone.validated()
            key = zone.name.strip().lower()
            if key in names:
                raise ValueError(f"Two zones are named {zone.name!r}: names must be different.")
            names.add(key)
            if limits and "X" in limits and "Y" in limits:
                (x_lo, x_hi), (y_lo, y_hi) = limits["X"], limits["Y"]
                if zone.x_max < x_lo or zone.x_min > x_hi or zone.y_max < y_lo or zone.y_min > y_hi:
                    raise ValueError(f"{zone.name} is entirely outside the machine travel.")
        return self

    def enabled_zones(self):
        return tuple(z for z in self.zones if z.enabled)


def unique_name(settings, base):
    taken = {z.name.strip().lower() for z in settings.zones}
    if base.lower() not in taken:
        return base
    n = 2
    while f"{base} {n}".lower() in taken:
        n += 1
    return f"{base} {n}"


def table_z(limits):
    """The table's Z: the lowest Z of the travel (where zones stand, the
    floor of their 3D box), or None when the limits aren't known yet."""
    try:
        return float(limits["Z"][0])
    except (TypeError, KeyError, IndexError, ValueError):
        return None


def vise_on_table_top(zone, limits):
    """The Top Z of `zone`'s jaws when the vise stands on the table (table
    + vise height), or None without the Z limits. Not above the travel."""
    table = table_z(limits)
    if table is None:
        return None
    top = table + zone.vise_height
    try:
        top = min(top, float(limits["Z"][1]))
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    return round(top, 3)


def on_table(settings, limits):
    """`settings` with every vise that stands on the table (vise_on_table)
    given its Top Z = table + its height; unchanged without the Z travel."""
    items = []
    for zone in settings.zones:
        if zone.kind == "vise" and zone.vise_on_table:
            top = vise_on_table_top(zone, limits)
            if top is not None and zone.z_top != top:
                zone = replace(zone, z_top=top)
        items.append(zone)
    items = tuple(items)
    return settings if items == settings.zones else replace(settings, zones=items)


def new_zone(settings, kind, x_min=None, y_min=None, x_max=None, y_max=None, limits=None):
    """A zone of `kind` with a unique name: at the given rectangle, or its
    default size in the middle of the travel. A vise stands on the table
    (its Top Z = table + its height) when the Z limits are known."""
    label, (w, d), _h = KINDS[kind]
    if x_min is None:
        if limits and "X" in limits and "Y" in limits:
            cx, cy = (sum(limits["X"]) / 2.0, sum(limits["Y"]) / 2.0)
        else:
            cx, cy = w / 2.0, d / 2.0
        x_min, x_max, y_min, y_max = cx - w / 2, cx + w / 2, cy - d / 2, cy + d / 2
    zone = Zone(
        name=unique_name(settings, label), kind=kind,
        x_min=round(min(x_min, x_max), 3), x_max=round(max(x_min, x_max), 3),
        y_min=round(min(y_min, y_max), 3), y_max=round(max(y_min, y_max), 3),
    ).validated()
    if kind == "vise" and (top := vise_on_table_top(zone, limits)) is not None:
        zone = replace(zone, z_top=top).validated()
    return zone


# -- the vise's parts and its opening ----------------------------------------

@dataclass(frozen=True)
class ViseLayout:
    """A vise zone in machine coordinates. It lies along the zone's longer
    side (`along_x`), the handle at the low end, the fixed jaw at the high
    end. "a" runs along the vise, "b" across it."""
    along_x: bool
    a0: float               # handle end
    a1: float               # fixed jaw end
    b0: float
    b1: float
    body_start: float       # where the body starts, past the handle
    moving_inner: float     # the movable jaw's clamping face
    fixed_inner: float      # the fixed jaw's clamping face
    top: float              # top of the jaws (the zone's top Z)
    floor: float            # bottom of the jaws: what lies between them
    bottom: float           # foot of the vise

    @property
    def length(self):
        return self.a1 - self.a0

    @property
    def opening(self):
        return self.fixed_inner - self.moving_inner

    def xy(self, a0, a1, b0, b1):
        """(x_min, x_max, y_min, y_max) of a rectangle given along / across."""
        return (a0, a1, b0, b1) if self.along_x else (b0, b1, a0, a1)

    def opening_rect(self):
        """The gap between the jaws, (x_min, x_max, y_min, y_max)."""
        return self.xy(self.moving_inner, self.fixed_inner, self.b0, self.b1)


def vise_layout(zone):
    """The vise's parts in machine coordinates, or None for a zone that is
    not a vise or has no top Z (nothing to measure the jaws from)."""
    if zone.kind != "vise" or zone.z_top is None:
        return None
    along_x = zone.width >= zone.depth
    if along_x:
        a0, a1, b0, b1 = zone.x_min, zone.x_max, zone.y_min, zone.y_max
    else:
        a0, a1, b0, b1 = zone.y_min, zone.y_max, zone.x_min, zone.x_max
    length = a1 - a0
    fixed_inner = a1 - VISE_FIXED_JAW * length
    return ViseLayout(
        along_x=along_x, a0=a0, a1=a1, b0=b0, b1=b1,
        body_start=a0 + VISE_HANDLE * length,
        moving_inner=fixed_inner - zone.vise_opening, fixed_inner=fixed_inner,
        top=zone.z_top, floor=zone.z_top - zone.vise_jaw_height,
        bottom=zone.z_top - zone.vise_height,
    )


def vise_sized(zone, size_key):
    """`zone` as the standard vise `size_key` (VISE_SIZES): its footprint
    resized from the handle-end corner, keeping which way it lies; the
    opening kept if it still fits."""
    _label, length, width, height, jaw_height = VISE_SIZES[size_key]
    along_x = zone.width >= zone.depth
    w, d = (length, width) if along_x else (width, length)
    parallel = zone.vise_parallel_height
    if zone.vise_parallels and parallel >= jaw_height:
        parallel = round(jaw_height / 2.0, 3)   # still lower than the new jaws
    return replace(
        zone, kind="vise", x_max=round(zone.x_min + w, 3), y_max=round(zone.y_min + d, 3),
        vise_height=height, vise_jaw_height=jaw_height, vise_parallel_height=parallel,
        vise_opening=min(zone.vise_opening, round(VISE_MAX_OPENING * length, 3)),
    ).validated()


def vise_size_label(size_key, units="mm"):
    """A standard vise size's button text in the machine's unit: its jaw
    width in inches on an inch machine (4"), in mm otherwise (100 mm)."""
    label, _length, jaw_width, _height, _jaw_height = VISE_SIZES[size_key]
    return label if units == "in" else f"{jaw_width:g} mm"


def vise_jaw_width(zone):
    """The jaws' width: the zone's size across the vise."""
    return min(zone.width, zone.depth)


def vise_with_jaw_width(zone, jaw_width):
    """`zone` with jaws `jaw_width` wide: its size across the vise changed
    around its middle line (where the screw is), its length kept."""
    jaw_width = float(jaw_width)
    if not 10.0 <= jaw_width <= 2000.0:
        raise ValueError(f"{zone.name}: the jaw width must be 10 to 2000 mm.")
    if zone.width >= zone.depth:
        middle = (zone.y_min + zone.y_max) / 2.0
        if jaw_width > zone.width:
            raise ValueError(f"{zone.name}: the jaws can't be wider than the vise is long.")
        changes = dict(y_min=round(middle - jaw_width / 2.0, 3), y_max=round(middle + jaw_width / 2.0, 3))
    else:
        middle = (zone.x_min + zone.x_max) / 2.0
        if jaw_width > zone.depth:
            raise ValueError(f"{zone.name}: the jaws can't be wider than the vise is long.")
        changes = dict(x_min=round(middle - jaw_width / 2.0, 3), x_max=round(middle + jaw_width / 2.0, 3))
    return replace(zone, **changes).validated()


def parallel_rects(zone):
    """The two parallels, [(x_min, x_max, y_min, y_max, z_bottom, z_top)]
    in machine coordinates: on the jaw floor against each jaw face, as
    long as the jaws are wide. Empty when the vise has none."""
    layout = vise_layout(zone)
    if layout is None or not zone.vise_parallels or zone.vise_opening <= 2 * PARALLEL_THICKNESS:
        return []
    top = layout.floor + zone.vise_parallel_height
    return [
        (*layout.xy(a0, a1, layout.b0, layout.b1), layout.floor, top)
        for a0, a1 in ((layout.moving_inner, layout.moving_inner + PARALLEL_THICKNESS),
                       (layout.fixed_inner - PARALLEL_THICKNESS, layout.fixed_inner))
    ]


def stock_seat(zone, layout):
    """Where the stock's bottom sits: on the parallels, or on the jaw floor."""
    if parallel_rects(zone):
        return layout.floor + zone.vise_parallel_height
    return layout.floor


def stock_rect(zone):
    """The stock held in the vise, (x_min, x_max, y_min, y_max, z_bottom,
    z_top) in machine coordinates, or None when there is none. Along the
    vise it fills the opening; across it is centred."""
    layout = vise_layout(zone)
    if layout is None or not zone.vise_stock or zone.vise_opening <= 0:
        return None
    width = zone.vise_stock_width or (layout.b1 - layout.b0)
    middle = (layout.b0 + layout.b1) / 2.0
    x0, x1, y0, y1 = layout.xy(layout.moving_inner, layout.fixed_inner,
                               middle - width / 2.0, middle + width / 2.0)
    bottom = stock_seat(zone, layout)
    return x0, x1, y0, y1, bottom, bottom + zone.vise_stock_height


def stock_box(zone, tool_radius):
    """(lo, hi) the tool tip may not enter while jogging: the stock grown
    by the tool radius on its sides, not on its top, so the tool can still
    be jogged down to touch it (touch-off). None without a stock."""
    rect = stock_rect(zone)
    if rect is None:
        return None
    x0, x1, y0, y1, _z0, z1 = rect
    r = max(0.0, float(tool_radius))
    return np.array([x0 - r, y0 - r, -_FAR]), np.array([x1 + r, y1 + r, z1])


def stock_from_ncam(zone, stock_size):
    """`zone` holding a stock of ncCam's `stock_size` (W along X, D along
    Y, H): the opening is its size along the vise (the way the jaws
    close), the stock width its size across, its height its thickness
    (it sits on the parallels, if any)."""
    along, across, height = _stock_axes(zone, stock_size)
    return replace(zone, vise_opening=along, vise_stock=True,
                   vise_stock_width=across, vise_stock_height=height).validated()


def _stock_axes(zone, stock_size):
    try:
        width, depth, height = (float(v) for v in stock_size)
    except (TypeError, ValueError):
        raise ValueError("The stock has no size yet: set it in ncCam first.") from None
    if not all(math.isfinite(v) and v > 0 for v in (width, depth, height)):
        raise ValueError("The stock has no size yet: set it in ncCam first.")
    along_x = zone.width >= zone.depth
    along, across = (width, depth) if along_x else (depth, width)
    return round(along, 3), round(across, 3), round(height, 3)


def opening_from_stock(zone, stock_size):
    """The opening that holds a stock of `stock_size` (W along X, D along
    Y, H): its size along the vise, the way the jaws close."""
    return _stock_axes(zone, stock_size)[0]


# -- fitting zones to the ATC rack and the TLS sensor ------------------------

def fit_atc(zone, atc_settings):
    """`zone` resized around every rack pocket, plus the slide-out path
    (slide_y) the tool takes from a pocket."""
    points = [atc_settings.pocket_position(p) for p in range(1, atc_settings.pockets + 1)]
    xs = [x for x, _ in points]
    ys = [y for _, y in points] + [y + atc_settings.slide_y for _, y in points]
    m = FIT_MARGIN["atc"]
    return replace(zone, x_min=round(min(xs) - m, 3), x_max=round(max(xs) + m, 3),
                   y_min=round(min(ys) - m, 3), y_max=round(max(ys) + m, 3)).validated()


def fit_tls(zone, tls_settings):
    m = FIT_MARGIN["tls"]
    x, y = tls_settings.sensor_x, tls_settings.sensor_y
    return replace(zone, x_min=round(x - m, 3), x_max=round(x + m, 3),
                   y_min=round(y - m, 3), y_max=round(y + m, 3)).validated()


# -- collision checks ---------------------------------------------------------

_FAR = 1.0e9


def zone_box(zone, margin):
    """(lo, hi) corners of the volume to keep out of, grown by `margin`."""
    top = _FAR if zone.z_top is None else zone.z_top + margin
    return (np.array([zone.x_min - margin, zone.y_min - margin, -_FAR]),
            np.array([zone.x_max + margin, zone.y_max + margin, top]))


def zone_boxes(zone, margin):
    """The volume to keep out of as [(lo, hi)] boxes, grown by `margin`.
    One box, except for a vise with an opening: the tool may go down
    between the jaws to `margin` above the jaw floor (the stock sits
    there), and keeps `margin` from both jaws and from the parallels; it
    may also move out of the opening at either end, across the vise. An
    opening narrower than twice the margin lets nothing through: the
    whole box again."""
    lo, hi = zone_box(zone, margin)
    layout = vise_layout(zone) if zone.vise_opening > 0 else None
    if layout is None:
        return [(lo, hi)]
    # The jaws are as wide as the zone, so the opening is open at both
    # ends across the vise: only the jaws (and the floor) are kept from.
    lo_a, hi_a = (lo[0], hi[0]) if layout.along_x else (lo[1], hi[1])
    ga0, ga1 = layout.moving_inner + margin, layout.fixed_inner - margin
    if ga1 <= ga0:
        return [(lo, hi)]
    floor = layout.floor + margin
    top = hi[2]
    boxes = [
        (lo, np.array([hi[0], hi[1], floor])),   # under the jaw floor: all of it
    ]
    # Above the floor: both jaws, from the zone's ends to the opening.
    for a0, a1 in ((lo_a, ga0), (ga1, hi_a)):
        if layout.along_x:
            boxes.append((np.array([a0, lo[1], floor]), np.array([a1, hi[1], top])))
        else:
            boxes.append((np.array([lo[0], a0, floor]), np.array([hi[0], a1, top])))
    for x0, x1, y0, y1, _z0, z1 in parallel_rects(zone):
        boxes.append((np.array([x0 - margin, y0 - margin, floor]),
                      np.array([x1 + margin, y1 + margin, z1 + margin])))
    return boxes


def _inside(p, boxes):
    return any(np.all(p >= lo) and np.all(p <= hi) for lo, hi in boxes)


def _segment_entry(p0, p1, lo, hi):
    """Per segment (rows of p0 -> p1), the fraction 0..1 where it first
    enters the box [lo, hi], or nan when it doesn't touch it. Slab method,
    vectorised; a segment starting inside enters at 0."""
    d = p1 - p0
    with np.errstate(divide="ignore", invalid="ignore"):
        t1 = (lo - p0) / d
        t2 = (hi - p0) / d
    near = np.minimum(t1, t2)
    far = np.maximum(t1, t2)
    # Parallel to a slab: inside it for any t, or never.
    parallel = d == 0
    inside_slab = (p0 >= lo) & (p0 <= hi)
    near = np.where(parallel, np.where(inside_slab, -np.inf, np.inf), near)
    far = np.where(parallel, np.where(inside_slab, np.inf, -np.inf), far)
    t_in = np.max(near, axis=1)
    t_out = np.min(far, axis=1)
    hit = (t_in <= t_out) & (t_out >= 0.0) & (t_in <= 1.0)
    return np.where(hit, np.clip(t_in, 0.0, 1.0), np.nan)


@dataclass(frozen=True)
class ZoneHit:
    zone: str
    segment: int        # index of the first move (point i -> i+1) that enters
    point: tuple        # where it enters (machine coordinates)


def path_hits(points, settings, tool_radius=0.0):
    """Every enabled zone the path (tool tip positions, machine coordinates)
    enters: [ZoneHit] in path order, plus the set of segment indices that
    touch a zone (to draw them red)."""
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    if len(pts) < 2:
        return [], set()
    p0, p1 = pts[:-1], pts[1:]
    margin = settings.clearance + max(0.0, float(tool_radius))
    hits, segments = [], set()
    for zone in settings.enabled_zones():
        entries = [_segment_entry(p0, p1, lo, hi) for lo, hi in zone_boxes(zone, margin)]
        with np.errstate(all="ignore"):
            entry = entries[0] if len(entries) == 1 else np.fmin.reduce(entries)
        touching = np.nonzero(~np.isnan(entry))[0]
        if not len(touching):
            continue
        segments.update(touching.tolist())
        i = int(touching[0])
        point = p0[i] + (p1[i] - p0[i]) * entry[i]
        hits.append(ZoneHit(zone.name, i, tuple(round(float(v), 3) for v in point)))
    hits.sort(key=lambda h: h.segment)
    return hits, segments


def zone_at(settings, point, tool_radius=0.0):
    """The first enabled zone `point` (tool tip) is inside, or None."""
    margin = settings.clearance + max(0.0, float(tool_radius))
    p = np.asarray(point, dtype=float)
    for zone in settings.enabled_zones():
        if _inside(p, zone_boxes(zone, margin)):
            return zone
    return None


def jog_limit(settings, start, axis_index, distance, tool_radius=0.0, include_stock=False):
    """How far (signed, same sign as `distance`) the tool can move from
    `start` along one axis before it would enter a zone, and that zone (or
    None when the whole move is clear). A tool already inside a zone may
    only move out of it: any move that goes deeper is limited to 0.
    `include_stock` (jogs): a stock held in a vise counts too, reported as
    a zone named "<vise> stock"."""
    margin = settings.clearance + max(0.0, float(tool_radius))
    p0 = np.asarray(start, dtype=float)
    p1 = p0.copy()
    p1[axis_index] += distance
    allowed, blocker = distance, None
    obstacles = [(zone, zone_boxes(zone, margin)) for zone in settings.enabled_zones()]
    if include_stock:
        for zone in settings.enabled_zones():
            box = stock_box(zone, tool_radius)
            if box is not None:
                obstacles.append((replace(zone, name=f"{zone.name} stock"), [box]))
    for zone, boxes in obstacles:
        inside = [(lo, hi) for lo, hi in boxes if np.all(p0 >= lo) and np.all(p0 <= hi)]
        if inside:
            # Inside already (a zone drawn around the tool, or a jog that
            # overshot): let it leave by the shortest way, block the rest.
            lo, hi = inside[0]
            centre = (lo[axis_index] + hi[axis_index]) / 2.0
            leaving = (p0[axis_index] - centre) * distance > 0
            if axis_index == 2 and hi[2] < _FAR:
                leaving = distance > 0
            if not leaving:
                return 0.0, zone
            continue
        for lo, hi in boxes:
            t = _segment_entry(p0[None, :], p1[None, :], lo, hi)[0]
            if not np.isnan(t):
                reach = distance * t
                if abs(reach) < abs(allowed):
                    allowed, blocker = float(reach), zone
    return allowed, blocker


# -- files --------------------------------------------------------------------

def _zone_from_dict(data):
    if not isinstance(data, dict):
        raise ValueError("a zone is not a JSON object")
    known = {f.name for f in fields(Zone)}
    values = {k: v for k, v in data.items() if k in known}
    if "name" not in values:
        raise ValueError("a zone has no name")
    for key in ("x_min", "x_max", "y_min", "y_max",
                "vise_opening", "vise_jaw_height", "vise_height", "vise_parallel_height",
                "vise_stock_width", "vise_stock_height"):
        if isinstance(values.get(key), int) and not isinstance(values.get(key), bool):
            values[key] = float(values[key])
    return Zone(**values).validated()


def load_settings(path):
    """(settings, problem): saved zones, or none plus the reason when the
    file is there but bad (missing alone is not a problem)."""
    path = Path(path)
    if not path.exists():
        return ZoneSettings(), None
    try:
        if path.stat().st_size > 1024 * 1024:
            raise ValueError("file is too large")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("zones", []), list):
            raise ValueError("not a zones file")
        zones = tuple(_zone_from_dict(z) for z in data.get("zones", []))
        clearance = data.get("clearance", ZoneSettings.clearance)
        return ZoneSettings(zones=zones, clearance=clearance).validated(), None
    except (OSError, ValueError, TypeError) as exc:
        # Loudly: running without the zones the operator set is less safe.
        return ZoneSettings(), f"{path.name}: {exc} - no zones are protected until you fix or redraw them"


def save_settings(path, settings, limits=None):
    settings.validated(limits)
    data = {
        "clearance": settings.clearance,
        "zones": [{f.name: getattr(z, f.name) for f in fields(Zone)} for z in settings.zones],
    }
    _write_atomic(Path(path), json.dumps(data, indent=2) + "\n")


def _write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def check_model_file(path):
    """`path` when it is an STL file the 3D view may load, else ValueError
    (wrong type, too big, or not STL)."""
    path = Path(path)
    if path.suffix.lower() not in MODEL_EXTENSIONS or not _MODEL_FILE.match(path.name):
        raise ValueError("Pick an .stl file (letters, digits, spaces and . ( ) + - in its name).")
    size = path.stat().st_size
    if size > MODEL_MAX_BYTES:
        raise ValueError(f"{path.name} is larger than {MODEL_MAX_BYTES // (1024 * 1024)} MB.")
    with path.open("rb") as handle:
        head = handle.read(84)
    # Binary STL: 80-byte header, triangle count, 50 bytes per triangle.
    # Some binary files also start with "solid", so the size decides first.
    binary = len(head) == 84 and 84 + int.from_bytes(head[80:84], "little") * 50 == size
    if not binary and head[:5].lower() != b"solid":
        raise ValueError(f"{path.name} is not an STL file.")
    return path


def import_model(path, folder):
    """Copy the STL at `path` into `folder` (zone_models) unless it is
    already there; returns its file name, the value a zone stores. Checked
    first (check_model_file); the copy is written atomically."""
    path = check_model_file(path)
    folder = Path(folder)
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    target = folder / path.name
    if path.resolve() == target.resolve():
        return path.name
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(folder))
    try:
        with os.fdopen(fd, "wb") as out, path.open("rb") as src:
            shutil.copyfileobj(src, out)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path.name


# -- MDI moves ------------------------------------------------------------------

_COMMENT = re.compile(r"\([^)]*\)|;.*$")
_WORD = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
_ARC_STEPS = 64


@dataclass(frozen=True)
class MdiState:
    """The interpreter's modal state an MDI line runs in."""
    incremental: bool = False   # G91
    inches: bool = False        # G20
    motion: int = 0             # G0 / G1 / G2 / G3 in effect
    offset: tuple = (0.0, 0.0, 0.0)   # G5x + G92: work zero in machine coordinates
    tool_z: float = 0.0         # tool length offset


def mdi_path(line, start, state=MdiState()):
    """The tool tip positions (machine coordinates) an MDI line moves
    through, from `start` (the tip now): [start, ..., end] for a G0/G1/G2/G3
    (or modal) move with X/Y/Z words, None when the line moves no axis or
    can't be followed (subroutine calls, G28/G30 to a stored position).
    Arcs (G17 plane, I/J or R) are cut into short straight pieces."""
    text = _COMMENT.sub("", line.upper()).strip()
    if not text or text.startswith("O") or "#" in text:
        return None
    words = _WORD.findall(text)
    g_codes = {round(float(v), 1) for letter, v in words if letter == "G"}
    if g_codes & {28.0, 30.0, 28.1, 30.1}:
        return None
    values = {letter: float(v) for letter, v in words if letter != "G"}
    axes = [a for a in "XYZ" if a in values]
    if not axes:
        return None
    incremental = state.incremental
    if 90.0 in g_codes:
        incremental = False
    if 91.0 in g_codes:
        incremental = True
    inches = state.inches
    if 20.0 in g_codes:
        inches = True
    if 21.0 in g_codes:
        inches = False
    scale = 25.4 if inches else 1.0
    motion = state.motion
    for g in (0.0, 1.0, 2.0, 3.0, 38.2, 38.3, 38.4, 38.5):
        if g in g_codes:
            motion = 2 if g == 2.0 else 3 if g == 3.0 else 1
    machine = 53.0 in g_codes

    start = tuple(float(v) for v in start)
    end = list(start)
    for i, axis in enumerate("XYZ"):
        if axis not in values:
            continue
        value = values[axis] * scale
        if machine:
            # G53: machine coordinates of the spindle; the tip is a tool
            # length below.
            end[i] = value - (state.tool_z if axis == "Z" else 0.0)
        elif incremental:
            end[i] = start[i] + value
        else:
            end[i] = value + state.offset[i]
    end = tuple(end)

    if motion in (2, 3) and not machine:
        arc = _arc_points(start, end, motion == 2, values, scale)
        if arc is not None:
            return arc
    return [start, end]


def _arc_points(start, end, clockwise, values, scale):
    sx, sy, sz = start
    ex, ey, ez = end
    if "I" in values or "J" in values:
        cx = sx + values.get("I", 0.0) * scale
        cy = sy + values.get("J", 0.0) * scale
    elif "R" in values:
        r = values["R"] * scale
        dx, dy = ex - sx, ey - sy
        chord = math.hypot(dx, dy)
        if chord < 1e-9 or abs(r) < chord / 2.0:
            return None
        h = math.sqrt(r * r - (chord / 2.0) ** 2)
        # Negative R: the long way round.
        side = (1 if clockwise else -1) * (1 if r > 0 else -1)
        cx = (sx + ex) / 2.0 + side * h * dy / chord
        cy = (sy + ey) / 2.0 - side * h * dx / chord
    else:
        return None
    radius = math.hypot(sx - cx, sy - cy)
    a0 = math.atan2(sy - cy, sx - cx)
    a1 = math.atan2(ey - cy, ex - cx)
    sweep = a1 - a0
    if clockwise and sweep >= 0:
        sweep -= 2 * math.pi
    elif not clockwise and sweep <= 0:
        sweep += 2 * math.pi
    points = []
    for k in range(_ARC_STEPS + 1):
        t = k / _ARC_STEPS
        a = a0 + sweep * t
        points.append((cx + radius * math.cos(a), cy + radius * math.sin(a), sz + (ez - sz) * t))
    points[-1] = end
    return points


def mdi_hit(line, start, settings, state=MdiState(), tool_radius=0.0):
    """The first zone the MDI line would enter, as (zone name, point), or
    None when it is clear or moves no axis. A tool already inside a zone
    may leave it: that zone only counts if the move ends inside it."""
    path = mdi_path(line, start, state)
    if path is None or not settings.enabled_zones():
        return None
    inside = {z.name for z in settings.enabled_zones()
              if zone_at(ZoneSettings(zones=(z,), clearance=settings.clearance), start, tool_radius)}
    end_zone = zone_at(settings, path[-1], tool_radius)
    if end_zone is not None and end_zone.name in inside:
        return end_zone.name, tuple(round(v, 3) for v in path[-1])
    others = ZoneSettings(zones=tuple(z for z in settings.zones if z.name not in inside),
                          clearance=settings.clearance)
    hits, _segments = path_hits(path, others, tool_radius)
    if hits:
        return hits[0].zone, hits[0].point
    return None


def mdi_lines_hit(lines, start, settings, state=MdiState(), tool_radius=0.0):
    """mdi_hit for lines that run one after the other: each is checked from
    where the one before it ends. A line that goes to a stored position
    (G28/G30, a #parameter) leaves the tool somewhere unknown, so the lines
    after it can't be checked and are let through, like a single one."""
    position = tuple(float(v) for v in start)
    for line in lines:
        hit = mdi_hit(line, position, settings, state, tool_radius)
        if hit is not None:
            return hit
        path = mdi_path(line, position, state)
        if path is not None:
            position = path[-1]
            continue
        text = _COMMENT.sub("", line.upper())
        if "#" in text or text.lstrip().startswith("O") or any(
            letter == "G" and round(float(v), 1) in (28.0, 30.0)
            for letter, v in _WORD.findall(text)
        ):
            return None
    return None


def step_model_name(path):
    """The STL name a STEP file is converted to: its name with every
    character a model name may not hold replaced, plus ".step.stl" (so it
    can't overwrite an STL of the same name)."""
    stem = re.sub(r"[^\w .()+-]", "_", Path(path).stem).strip(" .") or "model"
    return f"{stem[:80]}.step.stl"


def write_stl(path, vertices, triangles):
    """A binary STL of the mesh, written atomically."""
    vertices = np.asarray(vertices, dtype=np.float32)
    triangles = np.asarray(triangles, dtype=np.int64)
    corners = vertices[triangles]                       # (M, 3, 3)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, lengths, out=np.zeros_like(normals), where=lengths > 0)
    record = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("attribute", "<u2")])
    data = np.zeros(len(triangles), dtype=record)
    data["normal"] = normals
    data["corners"] = corners
    header = b"Lyemna zone model (converted from STEP)".ljust(80, b" ")
    body = header + len(triangles).to_bytes(4, "little") + data.tobytes()
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(body)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def convert_step_model(path, folder):
    """Read the STEP part at `path` (ncCam's reader, millimetres) and save it
    as an STL in `folder` (zone_models); returns the STL's name, the value a
    zone stores, and the reader's warnings (faces left out). ValueError with
    a message for the operator when the file can't be used. Slow for a big
    part: run it off the UI thread.

    A vendor's fixture model often has free-form (B-spline) faces the
    reader can't follow: they are left out (gaps in the model) rather than
    refusing the file - it is only shown, never machined."""
    from .nccam.step_reader import read_step   # only needed here

    path = Path(path)
    if path.suffix.lower() not in STEP_EXTENSIONS:
        raise ValueError("Pick a .step or .stp file.")
    mesh = read_step(path, skip_unsupported=True)   # StepError is a ValueError
    if len(mesh.triangles) == 0:
        raise ValueError(f"{path.name} has no surfaces the controller can show.")
    if 84 + 50 * len(mesh.triangles) > MODEL_MAX_BYTES:
        raise ValueError(f"{path.name} is too detailed to show ({len(mesh.triangles)} triangles).")
    folder = Path(folder)
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    name = step_model_name(path)
    write_stl(folder / name, mesh.vertices, mesh.triangles)
    return name, list(mesh.warnings)

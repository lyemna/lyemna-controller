# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The tool library: cutting bits, tool holders, and which bit and holder
each tool of the machine's tool table carries.

The LinuxCNC tool table stays the machine's truth (number, pocket,
diameter, length offset). It has no room for a bit's shape, so the library
lives beside it in tool_library.json next to the ini:

- cutters: a bit's type (flat, ball, V-bit, drill, ...) and sizes, in mm;
- holders: a holder's outline as segments from its bottom face upward,
  each with a height and a lower and upper diameter (the Fusion 360 model,
  so imported holders keep their shape);
- tools: tool number -> the bit, the holder and the stickout (the bit's
  length below the holder);
- defaults: the bit, holder and stickout of a tool that has none set.

The 3D views draw a tool from it (shape only: the tool length offset still
comes from the tool table), and ncCam reads the bit's type, flutes and
flute length from it instead of guessing them from the tool's name.

Every file is checked on load (types, ranges, sizes, references) and
written atomically. A Fusion 360 tool library (.json, or a .tools zip
with one inside) can be imported: its supported bits and their holders
are added, the rest is counted and skipped.

Types are data (CUTTER_TYPES): another machine type (lathe, plasma) adds
its own types and outline without changing the rest.
"""

import json
import math
import re
import uuid
import zipfile
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from .atc import _write_atomic

SETTINGS_FILE = "tool_library.json"
FORMAT = "lyemna-tool-library"
VERSION = 1

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_IMPORT_BYTES = 32 * 1024 * 1024     # vendor libraries can be large
MAX_CUTTERS = 5000
MAX_HOLDERS = 1000
MAX_SEGMENTS = 64
MAX_TOOL_NUMBER = 99999
MAX_TEXT = 80
MAX_NOTES = 400

CATEGORIES = (
    ("milling", "Milling"),
    ("hole", "Hole making"),
    ("cutting", "Cutting"),
    ("probe", "Probe"),
)
CATEGORY_NAMES = dict(CATEGORIES)

MATERIALS = (
    ("carbide", "Carbide"),
    ("hss", "HSS"),
    ("cobalt", "Cobalt"),
    ("diamond", "Diamond (PCD)"),
    ("ceramic", "Ceramic"),
    ("other", "Other"),
)
MATERIAL_NAMES = dict(MATERIALS)


@dataclass(frozen=True)
class CutterType:
    key: str
    name: str
    category: str
    # What ncCam cuts with it: "flat", "ball", "drill", "vbit", or None for
    # a type ncCam doesn't plan with.
    cam_kind: str
    # The type's own fields, shown in the editor besides the common ones.
    extra_fields: tuple = ()
    has_flutes: bool = True


CUTTER_TYPES = (
    CutterType("flat", "Flat end mill", "milling", "flat"),
    CutterType("ball", "Ball end mill", "milling", "ball"),
    # Planned as a flat end mill: the corner radius only leaves a little
    # more material in the floor's corners, never a gouge.
    CutterType("bull", "Bull nose end mill", "milling", "flat", ("corner_radius",)),
    CutterType("vbit", "V-bit / chamfer mill", "milling", "vbit", ("tip_angle", "tip_diameter")),
    CutterType("face", "Surfacing / face mill", "milling", "flat"),
    CutterType("drill", "Drill", "hole", "drill", ("tip_angle",)),
    CutterType("spot_drill", "Spot drill", "hole", None, ("tip_angle",)),
    CutterType("plasma", "Plasma torch", "cutting", None, has_flutes=False),
    CutterType("laser", "Laser head", "cutting", None, has_flutes=False),
    CutterType("probe", "Probe", "probe", None, has_flutes=False),
)
TYPE_BY_KEY = {t.key: t for t in CUTTER_TYPES}


@dataclass(frozen=True)
class NumberField:
    key: str
    label: str
    unit: str
    minimum: float
    maximum: float
    decimals: int = 2
    help: str = ""


CUTTER_FIELDS = (
    NumberField("diameter", "Diameter", "mm", 0.05, 300.0, 3,
                "Cutting diameter (a V-bit: its largest; a probe: the ball)"),
    NumberField("flutes", "Flutes", "", 0, 16, 0, "Number of cutting edges"),
    NumberField("flute_length", "Flute length", "mm", 0.1, 300.0, 2,
                "Length that cuts (a probe: the stylus)"),
    NumberField("shoulder_length", "Shoulder length", "mm", 0.1, 400.0, 2,
                "From the tip to where the shank starts"),
    NumberField("shank_diameter", "Shank diameter", "mm", 0.1, 100.0, 3,
                "Diameter held in the collet"),
    NumberField("overall_length", "Overall length", "mm", 1.0, 500.0, 2,
                "From the tip to the end of the shank"),
    NumberField("corner_radius", "Corner radius", "mm", 0.0, 50.0, 3,
                "Radius of the bottom corners"),
    NumberField("tip_angle", "Tip angle", "°", 1.0, 179.0, 1,
                "Included angle of the point (90° V-bit, 118° drill)"),
    NumberField("tip_diameter", "Tip diameter", "mm", 0.0, 100.0, 3,
                "Flat at the point of a V-bit (0 for a sharp point)"),
)
CUTTER_FIELD_BY_KEY = {f.key: f for f in CUTTER_FIELDS}
COMMON_FIELDS = ("diameter", "flutes", "flute_length", "shoulder_length",
                 "shank_diameter", "overall_length")

SEGMENT_FIELDS = (
    NumberField("height", "Height", "mm", 0.1, 300.0, 2),
    NumberField("lower_diameter", "Lower Ø", "mm", 0.1, 300.0, 2),
    NumberField("upper_diameter", "Upper Ø", "mm", 0.1, 300.0, 2),
)
STICKOUT_FIELD = NumberField("stickout", "Stickout", "mm", 1.0, 500.0, 2,
                             "Bit length below the holder")
MAX_HOLDER_HEIGHT = 600.0


class LibraryError(ValueError):
    """A library value or file is not valid; the message is for the operator."""


@dataclass(frozen=True)
class Cutter:
    id: str
    name: str
    type: str = "flat"
    diameter: float = 6.0
    flutes: int = 2
    flute_length: float = 20.0
    shoulder_length: float = 20.0
    shank_diameter: float = 6.0
    overall_length: float = 50.0
    corner_radius: float = 0.0
    tip_angle: float = 90.0
    tip_diameter: float = 0.0
    material: str = "carbide"
    vendor: str = ""
    product_id: str = ""
    notes: str = ""

    @property
    def kind(self):
        return TYPE_BY_KEY[self.type]

    @property
    def label(self):
        return self.name or default_cutter_name(self)

    def validated(self):
        _check_id(self.id)
        if self.type not in TYPE_BY_KEY:
            raise LibraryError(f"Unknown bit type {self.type!r}.")
        values = {}
        for spec in CUTTER_FIELDS:
            values[spec.key] = _check_number(spec, getattr(self, spec.key), self.label)
        values["flutes"] = int(round(values["flutes"]))
        cutter = replace(
            self, **values,
            name=_check_text(self.name, "Name", MAX_TEXT),
            vendor=_check_text(self.vendor, "Vendor", MAX_TEXT),
            product_id=_check_text(self.product_id, "Product id", MAX_TEXT),
            notes=_check_text(self.notes, "Notes", MAX_NOTES),
        )
        if cutter.material not in MATERIAL_NAMES:
            raise LibraryError(f"{cutter.label}: unknown material {cutter.material!r}.")
        if cutter.kind.has_flutes and cutter.flutes < 1:
            raise LibraryError(f"{cutter.label}: a {cutter.kind.name.lower()} needs at least 1 flute.")
        if cutter.shoulder_length < cutter.flute_length:
            raise LibraryError(f"{cutter.label}: the shoulder length can't be shorter than the flutes.")
        if cutter.overall_length <= cutter.shoulder_length:
            raise LibraryError(f"{cutter.label}: the overall length must be longer than the shoulder length.")
        if cutter.type == "bull" and cutter.corner_radius > cutter.diameter / 2:
            raise LibraryError(f"{cutter.label}: the corner radius can't be more than half the diameter.")
        if cutter.type == "vbit" and cutter.tip_diameter >= cutter.diameter:
            raise LibraryError(f"{cutter.label}: the tip diameter must be smaller than the diameter.")
        return cutter


@dataclass(frozen=True)
class Segment:
    height: float
    lower_diameter: float
    upper_diameter: float


@dataclass(frozen=True)
class Holder:
    id: str
    name: str
    segments: tuple = ()
    vendor: str = ""
    product_id: str = ""
    notes: str = ""

    @property
    def label(self):
        return self.name or "Holder"

    @property
    def height(self):
        return sum(s.height for s in self.segments)

    @property
    def max_diameter(self):
        return max((max(s.lower_diameter, s.upper_diameter) for s in self.segments), default=0.0)

    def validated(self):
        _check_id(self.id)
        name = _check_text(self.name, "Name", MAX_TEXT)
        if not self.segments:
            raise LibraryError(f"{self.label}: a holder needs at least one segment.")
        if len(self.segments) > MAX_SEGMENTS:
            raise LibraryError(f"{self.label}: at most {MAX_SEGMENTS} segments.")
        segments = []
        for seg in self.segments:
            if not isinstance(seg, Segment):
                raise LibraryError(f"{self.label}: bad segment.")
            segments.append(Segment(*(_check_number(spec, getattr(seg, spec.key), self.label)
                                      for spec in SEGMENT_FIELDS)))
        holder = replace(
            self, name=name, segments=tuple(segments),
            vendor=_check_text(self.vendor, "Vendor", MAX_TEXT),
            product_id=_check_text(self.product_id, "Product id", MAX_TEXT),
            notes=_check_text(self.notes, "Notes", MAX_NOTES),
        )
        if holder.height > MAX_HOLDER_HEIGHT:
            raise LibraryError(f"{self.label}: taller than {MAX_HOLDER_HEIGHT:g} mm.")
        return holder


@dataclass(frozen=True)
class ToolSetup:
    """What one tool of the table carries. Empty ids: the defaults."""
    cutter: str = ""
    holder: str = ""
    stickout: float = None      # mm, None: the default stickout


@dataclass(frozen=True)
class Defaults:
    cutter: str = ""
    holder: str = ""
    stickout: float = 30.0


@dataclass(frozen=True)
class Library:
    cutters: tuple = ()
    holders: tuple = ()
    tools: dict = field(default_factory=dict)       # int -> ToolSetup
    defaults: Defaults = Defaults()

    def cutter(self, cutter_id):
        return next((c for c in self.cutters if c.id == cutter_id), None)

    def holder(self, holder_id):
        return next((h for h in self.holders if h.id == holder_id), None)

    def setup(self, number):
        return self.tools.get(int(number), ToolSetup())

    def validated(self):
        if len(self.cutters) > MAX_CUTTERS:
            raise LibraryError(f"At most {MAX_CUTTERS} bits in the library.")
        if len(self.holders) > MAX_HOLDERS:
            raise LibraryError(f"At most {MAX_HOLDERS} holders in the library.")
        cutters = tuple(c.validated() for c in self.cutters)
        holders = tuple(h.validated() for h in self.holders)
        for items, what in ((cutters, "bit"), (holders, "holder")):
            ids = [i.id for i in items]
            if len(set(ids)) != len(ids):
                raise LibraryError(f"Two {what}s share one id.")
        cutter_ids = {c.id for c in cutters}
        holder_ids = {h.id for h in holders}
        tools = {}
        for number, setup in self.tools.items():
            if not isinstance(number, int) or not 1 <= number <= MAX_TOOL_NUMBER:
                raise LibraryError(f"Bad tool number {number!r}.")
            if setup.cutter and setup.cutter not in cutter_ids:
                raise LibraryError(f"Tool {number}: its bit is not in the library.")
            if setup.holder and setup.holder not in holder_ids:
                raise LibraryError(f"Tool {number}: its holder is not in the library.")
            stickout = setup.stickout
            if stickout is not None:
                stickout = _check_number(STICKOUT_FIELD, stickout, f"Tool {number}")
            if setup.cutter or setup.holder or stickout is not None:
                tools[number] = ToolSetup(setup.cutter, setup.holder, stickout)
        d = self.defaults
        if d.cutter and d.cutter not in cutter_ids:
            raise LibraryError("The default bit is not in the library.")
        if d.holder and d.holder not in holder_ids:
            raise LibraryError("The default holder is not in the library.")
        defaults = Defaults(d.cutter, d.holder, _check_number(STICKOUT_FIELD, d.stickout, "Default"))
        return Library(cutters, holders, tools, defaults)

    # -- edits (each returns a new library; validate before keeping it) ---

    def with_cutter(self, cutter):
        """`cutter` added, or replacing the one with its id."""
        cutters = [c for c in self.cutters if c.id != cutter.id]
        index = next((i for i, c in enumerate(self.cutters) if c.id == cutter.id), len(cutters))
        cutters.insert(index, cutter)
        return replace(self, cutters=tuple(cutters))

    def with_holder(self, holder):
        holders = [h for h in self.holders if h.id != holder.id]
        index = next((i for i, h in enumerate(self.holders) if h.id == holder.id), len(holders))
        holders.insert(index, holder)
        return replace(self, holders=tuple(holders))

    def without_cutter(self, cutter_id):
        """Removed, with the tools and defaults that used it back on the
        defaults (a tool never points at a missing bit)."""
        tools = {n: (replace(s, cutter="") if s.cutter == cutter_id else s) for n, s in self.tools.items()}
        defaults = self.defaults
        if defaults.cutter == cutter_id:
            defaults = replace(defaults, cutter="")
        return replace(self, cutters=tuple(c for c in self.cutters if c.id != cutter_id),
                       tools=tools, defaults=defaults)

    def without_holder(self, holder_id):
        tools = {n: (replace(s, holder="") if s.holder == holder_id else s) for n, s in self.tools.items()}
        defaults = self.defaults
        if defaults.holder == holder_id:
            defaults = replace(defaults, holder="")
        return replace(self, holders=tuple(h for h in self.holders if h.id != holder_id),
                       tools=tools, defaults=defaults)

    def with_setup(self, number, setup):
        tools = dict(self.tools)
        if setup.cutter or setup.holder or setup.stickout is not None:
            tools[int(number)] = setup
        else:
            tools.pop(int(number), None)
        return replace(self, tools=tools)

    def users_of(self, cutter_id=None, holder_id=None):
        """Tool numbers that carry this bit or holder."""
        return sorted(n for n, s in self.tools.items()
                      if (cutter_id and s.cutter == cutter_id) or (holder_id and s.holder == holder_id))

    # -- what a tool looks like --------------------------------------------

    def resolve(self, number, diameter=0.0):
        """(cutter, holder or None, stickout) to draw tool `number`: its own
        bit and holder, else the defaults, else a plain flat end mill of the
        tool table's diameter. The default bit takes the table's diameter,
        so a tool with no bit set still looks the size the machine thinks
        it is."""
        setup = self.setup(number) if number else ToolSetup()
        cutter = self.cutter(setup.cutter)
        if cutter is None:
            cutter = self.cutter(self.defaults.cutter)
            if cutter is None:
                cutter = generic_cutter(diameter if diameter > 0 else 3.0)
            elif diameter > 0 and abs(cutter.diameter - diameter) > 1e-6:
                cutter = sized_like(cutter, diameter)
        holder = self.holder(setup.holder) or self.holder(self.defaults.holder)
        stickout = setup.stickout if setup.stickout is not None else self.defaults.stickout
        # The holder can't swallow the flutes or let go of the shank.
        stickout = min(max(stickout, cutter.flute_length), cutter.overall_length)
        return cutter, holder, stickout

    def cam_info(self, number):
        """(kind, flutes, flute length) of the bit set on tool `number`, or
        None when it has none (ncCam then reads its name). kind is None for
        a bit ncCam doesn't cut with (probe, plasma, spot drill)."""
        cutter = self.cutter(self.setup(number).cutter)
        if cutter is None:
            return None
        return cutter.kind.cam_kind, max(1, cutter.flutes), cutter.flute_length

    def cam_tip(self, number):
        """(included tip angle in degrees, tip diameter) of the V-bit set on
        tool `number`, or None when it has no V-bit. ncCam's chamfers need
        both: the bit's cone must lie on the chamfer."""
        cutter = self.cutter(self.setup(number).cutter)
        if cutter is None or cutter.type != "vbit":
            return None
        return float(cutter.tip_angle), float(cutter.tip_diameter)


# -- checks ----------------------------------------------------------------

_ID = re.compile(r"[A-Za-z0-9_.-]{1,40}\Z")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _check_id(value):
    if not isinstance(value, str) or not _ID.match(value):
        raise LibraryError(f"Bad id {value!r}.")
    return value


def _check_text(value, label, limit):
    if not isinstance(value, str):
        raise LibraryError(f"{label} must be text.")
    value = value.strip()
    if len(value) > limit:
        raise LibraryError(f"{label}: at most {limit} characters.")
    if _CONTROL.search(value):
        raise LibraryError(f"{label}: no control characters.")
    return value


def check_text(value, label, limit=MAX_TEXT):
    """`value` stripped, or LibraryError (too long, control characters)."""
    return _check_text(value, label, limit)


def _check_number(spec, value, owner=""):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LibraryError(f"{owner}: {spec.label} must be a number.")
    value = float(value)
    if not math.isfinite(value) or not spec.minimum <= value <= spec.maximum:
        unit = f" {spec.unit}" if spec.unit else ""
        prefix = f"{owner}: " if owner else ""
        raise LibraryError(
            f"{prefix}{spec.label} must be between {spec.minimum:g} and {spec.maximum:g}{unit}."
        )
    return value


def parse_number(spec, text):
    """A typed value for `spec` (comma or point), checked against its range."""
    try:
        value = float(str(text).strip().replace(",", "."))
    except ValueError:
        raise LibraryError("Type a number.") from None
    return _check_number(spec, value)


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def default_cutter_name(cutter):
    d = f"Ø{cutter.diameter:g}"
    kind = TYPE_BY_KEY.get(cutter.type)
    name = kind.name if kind else cutter.type
    if cutter.type == "vbit":
        return f"{d} {cutter.tip_angle:g}° V-bit"
    if cutter.type == "bull":
        return f"{d} R{cutter.corner_radius:g} bull nose"
    if kind is not None and kind.has_flutes:
        return f"{d} {cutter.flutes}F {name.lower()}"
    return f"{d} {name.lower()}"


def generic_cutter(diameter):
    """A flat end mill for a tool with no bit: shaped from its diameter."""
    d = min(max(float(diameter), 0.05), 300.0)
    flute = min(300.0, max(2.0, 3 * d))
    return Cutter("generic", "", "flat", d, 2, flute, flute, d,
                  min(500.0, flute + max(20.0, 3 * d)))


def sized_like(cutter, diameter):
    """`cutter`'s shape at another diameter (drawing only): a shank as wide
    as the flutes stays as wide, the corner and tip stay inside."""
    d = min(max(float(diameter), 0.05), 300.0)
    shank = d if abs(cutter.shank_diameter - cutter.diameter) < 1e-6 else cutter.shank_diameter
    return replace(cutter, id="generic", name="", diameter=d, shank_diameter=shank,
                   corner_radius=min(cutter.corner_radius, d / 2),
                   tip_diameter=min(cutter.tip_diameter, d / 2))


def new_cutter(type_key):
    """A new bit of `type_key` with sizes that fit its type."""
    base = dict(diameter=6.0, flutes=2, flute_length=20.0, shoulder_length=22.0,
                shank_diameter=6.0, overall_length=50.0)
    base.update({
        "ball": {},
        "bull": dict(flutes=4, corner_radius=1.0),
        "vbit": dict(diameter=12.0, flute_length=6.0, shoulder_length=8.0, shank_diameter=6.35,
                     tip_angle=90.0, tip_diameter=0.2, overall_length=45.0),
        "face": dict(diameter=22.0, flute_length=4.0, shoulder_length=10.0, overall_length=45.0),
        "drill": dict(material="hss", flute_length=40.0, shoulder_length=40.0,
                      overall_length=70.0, tip_angle=118.0),
        "spot_drill": dict(flute_length=12.0, shoulder_length=14.0, tip_angle=90.0),
        "plasma": dict(diameter=1.5, flutes=0, flute_length=12.0, shoulder_length=14.0,
                       shank_diameter=20.0, overall_length=80.0),
        "laser": dict(diameter=0.2, flutes=0, flute_length=10.0, shoulder_length=12.0,
                      shank_diameter=22.0, overall_length=60.0),
        "probe": dict(diameter=2.0, flutes=0, flute_length=20.0, shoulder_length=25.0,
                      shank_diameter=20.0, overall_length=70.0),
    }.get(type_key, {}))
    cutter = Cutter(new_id("c"), "", type_key, **base)
    return replace(cutter, name=default_cutter_name(cutter))


def new_holder():
    return Holder(new_id("h"), "New holder", (Segment(15.0, 28.0, 34.0), Segment(20.0, 34.0, 34.0)))


# -- built-in starting library ---------------------------------------------

def default_library():
    """Generic metric bits and holders, so a new machine starts with a
    useful library. The sizes are typical catalogue values, not a vendor's
    data: check them against your own tools."""
    def cutter(cid, type_key, d, flutes, fl, sl, sd, oal, **more):
        c = Cutter(cid, "", type_key, d, flutes, fl, sl, sd, oal, vendor="Generic", **more)
        return replace(c, name=default_cutter_name(c))

    cutters = (
        cutter("flat-3-2f", "flat", 3.0, 2, 12.0, 14.0, 3.0, 38.0),
        cutter("flat-4-2f", "flat", 4.0, 2, 14.0, 16.0, 4.0, 50.0),
        cutter("flat-6-2f", "flat", 6.0, 2, 22.0, 24.0, 6.0, 60.0),
        cutter("flat-6-1f", "flat", 6.0, 1, 22.0, 24.0, 6.0, 60.0),
        cutter("flat-8-3f", "flat", 8.0, 3, 25.0, 28.0, 8.0, 60.0),
        cutter("ball-3-2f", "ball", 3.0, 2, 12.0, 14.0, 3.0, 38.0),
        cutter("ball-6-2f", "ball", 6.0, 2, 22.0, 24.0, 6.0, 60.0),
        cutter("bull-6-r1", "bull", 6.0, 4, 16.0, 18.0, 6.0, 50.0, corner_radius=1.0),
        cutter("vbit-90", "vbit", 12.0, 2, 6.0, 8.0, 6.35, 45.0, tip_angle=90.0, tip_diameter=0.2),
        cutter("vbit-60", "vbit", 12.0, 2, 10.0, 12.0, 6.35, 45.0, tip_angle=60.0, tip_diameter=0.1),
        cutter("face-22", "face", 22.0, 2, 4.0, 10.0, 6.35, 45.0),
        cutter("drill-3", "drill", 3.0, 2, 33.0, 33.0, 3.0, 61.0, tip_angle=118.0, material="hss"),
        cutter("drill-5", "drill", 5.0, 2, 52.0, 52.0, 5.0, 86.0, tip_angle=118.0, material="hss"),
        cutter("drill-6", "drill", 6.0, 2, 57.0, 57.0, 6.0, 93.0, tip_angle=118.0, material="hss"),
        cutter("spot-6-90", "spot_drill", 6.0, 2, 12.0, 14.0, 6.0, 50.0, tip_angle=90.0),
        cutter("probe-2", "probe", 2.0, 0, 20.0, 25.0, 20.0, 70.0, material="other"),
    )

    def holder(hid, name, *segments):
        return Holder(hid, name, tuple(Segment(*s) for s in segments), vendor="Generic")

    # Bottom face up: collet nut (chamfered), then the holder's body,
    # flange and taper for the ATC holders.
    holders = (
        holder("er11-nut", "ER11 collet nut", (3, 13, 16), (10, 16, 16)),
        holder("er16-nut", "ER16 collet nut", (4, 22, 28), (14, 28, 28)),
        holder("er20-nut", "ER20 collet nut", (4, 28, 34), (15, 34, 34)),
        holder("er25-nut", "ER25 collet nut", (4, 35, 42), (16, 42, 42)),
        holder("er32-nut", "ER32 collet nut", (5, 40, 50), (17, 50, 50)),
        holder("iso30-er20", "ISO30 ER20 holder", (4, 28, 34), (15, 34, 34), (25, 32, 40),
               (16, 50, 50), (47.8, 31.75, 17.8), (12, 12, 12)),
        holder("bt30-er20", "BT30 ER20 holder", (4, 28, 34), (15, 34, 34), (20, 32, 40),
               (22, 46, 46), (48.4, 31.75, 17.6), (14, 12, 12)),
        holder("iso20-er16", "ISO20 ER16 holder", (4, 22, 28), (14, 28, 28), (12, 26, 30),
               (10, 36, 36), (31.5, 20, 12), (10, 8, 8)),
    )
    return Library(cutters, holders, {}, Defaults("flat-6-2f", "er16-nut", 30.0)).validated()


# -- file ------------------------------------------------------------------

def _cutter_to_dict(c):
    return {f.name: getattr(c, f.name) for f in fields(Cutter)}


def _holder_to_dict(h):
    return {
        "id": h.id, "name": h.name, "vendor": h.vendor, "product_id": h.product_id,
        "notes": h.notes,
        "segments": [[s.height, s.lower_diameter, s.upper_diameter] for s in h.segments],
    }


def to_dict(library):
    return {
        "format": FORMAT,
        "version": VERSION,
        "defaults": {"cutter": library.defaults.cutter, "holder": library.defaults.holder,
                     "stickout": library.defaults.stickout},
        "tools": {str(n): {"cutter": s.cutter, "holder": s.holder, "stickout": s.stickout}
                  for n, s in sorted(library.tools.items())},
        "cutters": [_cutter_to_dict(c) for c in library.cutters],
        "holders": [_holder_to_dict(h) for h in library.holders],
    }


def _require(condition, message):
    if not condition:
        raise LibraryError(message)


def _cutter_from_dict(data):
    _require(isinstance(data, dict), "A bit must be an object.")
    known = {f.name for f in fields(Cutter)}
    values = {k: v for k, v in data.items() if k in known}
    _require("id" in values, "A bit has no id.")
    values.setdefault("name", "")
    try:
        return Cutter(**values)
    except TypeError as exc:
        raise LibraryError(f"Bad bit: {exc}") from None


def _holder_from_dict(data):
    _require(isinstance(data, dict), "A holder must be an object.")
    segments = data.get("segments")
    _require(isinstance(segments, list) and len(segments) <= MAX_SEGMENTS,
             "A holder's segments must be a list.")
    parsed = []
    for seg in segments:
        _require(isinstance(seg, list) and len(seg) == 3, "A segment is [height, lower Ø, upper Ø].")
        parsed.append(Segment(*seg))
    return Holder(data.get("id"), data.get("name", ""), tuple(parsed), data.get("vendor", ""),
                  data.get("product_id", ""), data.get("notes", ""))


def from_dict(data):
    """A validated Library from a parsed file; LibraryError when invalid."""
    _require(isinstance(data, dict), "Not a tool library.")
    _require(data.get("format") == FORMAT, "Not a Lyemna tool library.")
    version = data.get("version")
    _require(isinstance(version, int) and not isinstance(version, bool) and 1 <= version <= VERSION,
             f"Unsupported library version {version!r}.")
    cutters = data.get("cutters", [])
    holders = data.get("holders", [])
    _require(isinstance(cutters, list) and len(cutters) <= MAX_CUTTERS, "Too many bits.")
    _require(isinstance(holders, list) and len(holders) <= MAX_HOLDERS, "Too many holders.")
    tools = {}
    raw_tools = data.get("tools", {})
    _require(isinstance(raw_tools, dict) and len(raw_tools) <= MAX_TOOL_NUMBER, "Bad tools.")
    for key, value in raw_tools.items():
        _require(isinstance(key, str) and key.isdigit() and len(key) <= 5, f"Bad tool number {key!r}.")
        _require(isinstance(value, dict), f"Tool {key}: must be an object.")
        tools[int(key)] = ToolSetup(value.get("cutter", "") or "", value.get("holder", "") or "",
                                    value.get("stickout"))
    raw_defaults = data.get("defaults", {})
    _require(isinstance(raw_defaults, dict), "Bad defaults.")
    defaults = Defaults(raw_defaults.get("cutter", "") or "", raw_defaults.get("holder", "") or "",
                        raw_defaults.get("stickout", Defaults.stickout))
    library = Library(tuple(_cutter_from_dict(c) for c in cutters),
                      tuple(_holder_from_dict(h) for h in holders), tools, defaults)
    return library.validated()


def load_library(path):
    """(library, problem or None). No file: the built-in library. A bad
    file: the built-in library and the reason (the file is left as it is
    until the next save, which keeps a .bad copy of it)."""
    path = Path(path)
    if not path.exists():
        return default_library(), None
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise LibraryError(f"larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
        data = json.loads(path.read_text(encoding="utf-8"))
        return from_dict(data), None
    except (OSError, ValueError) as exc:     # LibraryError and JSON errors are ValueErrors
        return default_library(), f"{path.name}: {exc} - using the built-in tool library"


def save_library(path, library):
    library = library.validated()
    text = json.dumps(to_dict(library), indent=1, ensure_ascii=False) + "\n"
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        raise LibraryError("The library is too large to save.")
    _write_atomic(Path(path), text)
    return library


# -- Fusion 360 import -----------------------------------------------------

FUSION_TYPES = {
    "flat end mill": "flat",
    "ball end mill": "ball",
    "bull nose end mill": "bull",
    "chamfer mill": "vbit",
    "face mill": "face",
    "drill": "drill",
    "spot drill": "spot_drill",
    "plasma cutter": "plasma",
    "laser cutter": "laser",
    "probe": "probe",
}
IMPORT_EXTENSIONS = (".json", ".tools")
_FUSION_MATERIALS = {"carbide": "carbide", "hss": "hss", "cobalt": "cobalt",
                     "ceramics": "ceramic", "ceramic": "ceramic", "diamond": "diamond"}


@dataclass
class ImportResult:
    cutters: list
    holders: list
    skipped: dict       # reason -> count

    @property
    def skipped_count(self):
        return sum(self.skipped.values())


def _read_import_text(path):
    path = Path(path)
    if path.stat().st_size > MAX_IMPORT_BYTES:
        raise LibraryError(f"The file is larger than {MAX_IMPORT_BYTES // (1024 * 1024)} MB.")
    if zipfile.is_zipfile(path):
        # A .tools file is a zip with the library's JSON inside. Only its
        # declared size is trusted after a capped read, so a zip bomb can't
        # fill the memory.
        with zipfile.ZipFile(path) as archive:
            members = [m for m in archive.infolist() if m.filename.lower().endswith(".json")]
            _require(members, "No tool library (.json) in this file.")
            member = members[0]
            _require(member.file_size <= MAX_IMPORT_BYTES, "The library inside is too large.")
            with archive.open(member) as handle:
                raw = handle.read(MAX_IMPORT_BYTES + 1)
            _require(len(raw) <= MAX_IMPORT_BYTES, "The library inside is too large.")
    else:
        raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise LibraryError("The file is not UTF-8 text.") from None


def _fusion_number(geometry, key, scale, default=None):
    """geometry[key] in mm (times `scale`), or `default` (already in mm)."""
    value = geometry.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise LibraryError(f"{key} is not a number")
    return float(value) * scale


def _fusion_scale(entry):
    unit = str(entry.get("unit", "millimeters")).lower()
    return 25.4 if unit.startswith("inch") else 1.0


def _fusion_holder(data, scale_hint):
    segments = data.get("segments")
    _require(isinstance(segments, list) and segments, "no segments")
    _require(len(segments) <= MAX_SEGMENTS, "too many segments")
    scale = _fusion_scale(data) if "unit" in data else scale_hint
    parsed = []
    for seg in segments:
        _require(isinstance(seg, dict), "bad segment")
        parsed.append(Segment(_fusion_number(seg, "height", scale),
                              _fusion_number(seg, "lower-diameter", scale),
                              _fusion_number(seg, "upper-diameter", scale)))
    name = _clip(data.get("description") or data.get("product-id") or "Holder")
    return Holder(new_id("h"), name, tuple(parsed), _clip(data.get("vendor", "")),
                  _clip(data.get("product-id", ""))).validated()


def _clip(value, limit=MAX_TEXT):
    text = value if isinstance(value, str) else ""
    return _CONTROL.sub(" ", text).strip()[:limit]


def _fusion_cutter(entry, type_key):
    geometry = entry.get("geometry")
    _require(isinstance(geometry, dict), "no geometry")
    s = _fusion_scale(entry)
    d = _fusion_number(geometry, "DC", s)
    _require(d is not None, "no diameter")
    flute = _fusion_number(geometry, "LCF", s, 2.0 * d)
    shoulder = max(flute, _fusion_number(geometry, "shoulder-length", s, flute))
    shank = _fusion_number(geometry, "SFDM", s, d) or d
    oal = _fusion_number(geometry, "OAL", s, None)
    if oal is None or oal <= shoulder:
        oal = shoulder + max(10.0, 2.0 * shank)
    flutes = geometry.get("NOF", 2)
    flutes = int(flutes) if isinstance(flutes, (int, float)) and not isinstance(flutes, bool) else 2
    kind = TYPE_BY_KEY[type_key]
    if not kind.has_flutes:
        flutes = 0
    more = {}
    if type_key == "bull":
        more["corner_radius"] = _fusion_number(geometry, "RE", s, 0.0)
    if type_key == "vbit":
        # Fusion keeps a chamfer mill's half angle (TA); an included angle
        # is what's printed on V-bits.
        half = _fusion_number(geometry, "TA", 1.0, 45.0)
        more["tip_angle"] = 2.0 * half
        more["tip_diameter"] = _fusion_number(geometry, "tip-diameter", s, 0.0)
    if type_key in ("drill", "spot_drill"):
        more["tip_angle"] = _fusion_number(geometry, "SIG", 1.0, 118.0 if type_key == "drill" else 90.0)
    material = _FUSION_MATERIALS.get(str(entry.get("BMC", "")).lower(), "other")
    cutter = Cutter(new_id("c"), "", type_key, d, flutes, flute, shoulder, shank, oal, **more,
                    material=material, vendor=_clip(entry.get("vendor", "")),
                    product_id=_clip(entry.get("product-id", "")))
    name = _clip(entry.get("description", "")) or default_cutter_name(cutter)
    return replace(cutter, name=name).validated()


def import_fusion(path):
    """Bits and holders from a Fusion 360 tool library file. Nothing is
    added to a library here: the caller merges the result. LibraryError
    when the file isn't a Fusion library at all."""
    try:
        data = json.loads(_read_import_text(path))
    except json.JSONDecodeError as exc:
        raise LibraryError(f"Not a valid JSON file ({exc.msg}, line {exc.lineno}).") from None
    _require(isinstance(data, dict) and isinstance(data.get("data"), list),
             "Not a Fusion 360 tool library (no \"data\" list).")
    cutters, holders, skipped = [], [], {}
    seen_holders = {}

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    def keep_holder(holder):
        # Fusion repeats a tool's holder in every tool: keep one copy.
        key = (holder.name, holder.segments)
        if key not in seen_holders:
            seen_holders[key] = holder
            holders.append(holder)
        return seen_holders[key]

    for entry in data["data"]:
        if len(cutters) >= MAX_CUTTERS or len(holders) >= MAX_HOLDERS:
            skip("over the library's size limit")
            continue
        if not isinstance(entry, dict):
            skip("not a tool")
            continue
        fusion_type = str(entry.get("type", "")).lower()
        try:
            if fusion_type == "holder":
                keep_holder(_fusion_holder(entry, _fusion_scale(entry)))
                continue
            type_key = FUSION_TYPES.get(fusion_type)
            if type_key is None:
                skip(f"type not supported: {fusion_type or 'none'}")
                continue
            cutter = _fusion_cutter(entry, type_key)
        except (LibraryError, TypeError, ValueError) as exc:
            skip(f"bad values ({exc})" if len(str(exc)) < 60 else "bad values")
            continue
        cutters.append(cutter)
        holder_data = entry.get("holder")
        if isinstance(holder_data, dict) and holder_data.get("segments"):
            try:
                keep_holder(_fusion_holder(holder_data, _fusion_scale(entry)))
            except (LibraryError, TypeError, ValueError):
                skip("holder with bad values")
    return ImportResult(cutters, holders, skipped)


def merged(library, result):
    """`library` with an import's bits and holders added (holders already
    in the library by name and shape are not added again)."""
    known = {(h.name, h.segments) for h in library.holders}
    holders = [h for h in result.holders if (h.name, h.segments) not in known]
    return replace(library, cutters=library.cutters + tuple(result.cutters),
                   holders=library.holders + tuple(holders)).validated()


# -- outlines --------------------------------------------------------------
#
# A tool is drawn as solids of revolution around Z: each outline is a list
# of (radius, z) points from the axis at its bottom to the axis at its top.
# The bit's tip is at z = 0 and the holder's bottom face at the stickout.

_ARC_STEPS = 10


def _arc(cx, cz, radius, start, end, steps=_ARC_STEPS):
    return [(cx + radius * math.cos(a), cz + radius * math.sin(a))
            for a in (start + (end - start) * i / steps for i in range(steps + 1))]


def _tip_outline(c):
    """The cutting end, from (0, 0) up to the flutes' top, and the radius
    there."""
    r = c.diameter / 2
    top = c.flute_length
    if c.type == "ball":
        pts = _arc(0.0, r, r, -math.pi / 2, 0.0)
        if top < r:
            pts = [p for p in pts if p[1] <= top] + [(math.sqrt(max(0.0, r * r - (r - top) ** 2)), top)]
            return pts, pts[-1][0]
    elif c.type == "bull":
        rc = min(c.corner_radius, r)
        pts = [(0.0, 0.0)] + _arc(r - rc, rc, rc, -math.pi / 2, 0.0) if rc > 0 else [(0.0, 0.0), (r, 0.0)]
    elif c.type in ("vbit", "drill", "spot_drill"):
        half = math.radians(c.tip_angle / 2)
        flat = c.tip_diameter / 2 if c.type == "vbit" else 0.0
        cone = (r - flat) / math.tan(half)
        if cone >= top:
            edge = flat + top * math.tan(half)
            return [(0.0, 0.0), (flat, 0.0), (edge, top)], edge
        pts = [(0.0, 0.0), (flat, 0.0), (r, cone)]
    elif c.type in ("plasma", "laser"):
        # The nozzle: a small orifice widening up to the torch body.
        body = max(r, c.shank_diameter / 2)
        return [(0.0, 0.0), (max(r, 0.3), 0.0), (body * 0.6, top * 0.6), (body, top)], body
    elif c.type == "probe":
        stylus = min(r * 0.5, c.shank_diameter / 2)
        end = math.acos(min(1.0, stylus / r))
        pts = _arc(0.0, r, r, -math.pi / 2, end, _ARC_STEPS + 4)
        return pts + [(stylus, top)], stylus
    else:
        pts = [(0.0, 0.0), (r, 0.0)]
    if pts[-1][1] < top:
        pts.append((r, top))
    return pts, pts[-1][0]


def cutter_outlines(c):
    """[("flute", outline), ("shank", outline)] of a Cutter."""
    tip, top_radius = _tip_outline(c)
    flute_top = c.flute_length
    flute = tip + [(0.0, flute_top)]
    shank_r = c.shank_diameter / 2
    neck_r = min(top_radius, shank_r)
    shank = [(0.0, flute_top), (top_radius, flute_top)]
    z = flute_top
    if c.shoulder_length > flute_top:
        shank += [(neck_r, flute_top), (neck_r, c.shoulder_length)]
        z = c.shoulder_length
        last = neck_r
    else:
        last = top_radius
    if shank_r > last:
        # A 45° step up to a wider shank, as ground on most bits.
        rise = min(shank_r - last, max(0.0, c.overall_length - z) * 0.5)
        shank.append((shank_r, z + rise))
    else:
        shank.append((shank_r, z))
    shank += [(shank_r, c.overall_length), (0.0, c.overall_length)]
    return [("flute", _clean(flute)), ("shank", _clean(shank))]


def holder_outline(h):
    pts = [(0.0, 0.0)]
    z = 0.0
    for s in h.segments:
        pts.append((s.lower_diameter / 2, z))
        z += s.height
        pts.append((s.upper_diameter / 2, z))
    pts.append((0.0, z))
    return _clean(pts)


def _clean(points):
    """Without repeated points (they make zero-area faces when revolved)."""
    out = []
    for r, z in points:
        p = (round(float(r), 6), round(float(z), 6))
        if not out or out[-1] != p:
            out.append(p)
    return out


def tool_outlines(cutter, holder=None, stickout=30.0):
    """[(part, outline)] of a whole tool, part in "flute", "shank",
    "holder"; the holder's outline is moved up to the stickout."""
    parts = cutter_outlines(cutter)
    if holder is not None and holder.segments:
        parts.append(("holder", [(r, z + stickout) for r, z in holder_outline(holder)]))
    return parts

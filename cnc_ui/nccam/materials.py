# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Materials, the tools ncCam can use, and the cutting values for a pair.

Tools come from the machine's tool table. A tool with a bit set in the
tool library (cnc_ui/tool_library.py) takes its type, flutes and flute
length from that bit. Otherwise the table has only a number, a diameter
and a name, so the name tells the rest (case does not matter):

- "ball" -> ball end mill; "drill" -> drill; "v-bit", "vbit", "chamfer",
  "engrav" -> V-bit (not used by ncCam); anything else -> flat end mill
- flutes: "1F", "2 flute", "single flute" (default 2)
- cutting length: "CL22" or "cut length 22" (mm), used for the depth check

Cutting values start from a chip load per tooth for a 6 mm tool in each
material, scaled with the diameter, then are held inside the machine's
feed and spindle limits. They are conservative starting values for a
router; the operator still owns the feed override.
"""

import math
import re
from dataclasses import dataclass

QUALITIES = ("Fast", "Balanced", "Smooth")
DEFAULT_QUALITY = "Balanced"

# (roughing stepover x D, wall stock left for the finishing pass (mm))
_QUALITY = {
    "Fast": (0.5, 0.0),
    "Balanced": (0.4, 0.2),
    "Smooth": (0.3, 0.2),
}


@dataclass(frozen=True)
class Material:
    key: str
    name: str
    hint: str
    chip_load_6mm: float    # mm per tooth for a 6 mm tool
    surface_speed: float    # m/min
    depth_factor: float     # stepdown as a fraction of the diameter
    ramp_degrees: float


MATERIALS = (
    Material("softwood", "Softwood", "Pine, cedar", 0.20, 340, 0.75, 5.0),
    Material("hardwood", "Hardwood", "Oak, maple, walnut", 0.15, 340, 0.5, 4.0),
    Material("mdf", "MDF / Plywood", "Sheet goods", 0.18, 340, 0.5, 5.0),
    Material("plastic", "Plastic", "Acrylic, HDPE", 0.12, 250, 0.5, 3.0),
    Material("aluminium", "Aluminium", "6061", 0.03, 200, 0.2, 2.0),
    Material("foam", "Foam", "Tooling board", 0.30, 340, 1.0, 10.0),
)
MATERIAL_BY_KEY = {m.key: m for m in MATERIALS}
DEFAULT_MATERIAL = "mdf"


@dataclass(frozen=True)
class MachineLimits:
    max_feed: float = 3000.0    # mm/min ([TRAJ] MAX_LINEAR_VELOCITY)
    rapid: float = 3000.0       # mm/min, for the run time
    rpm_min: float = 6000.0
    rpm_max: float = 24000.0
    travel: tuple = None        # ((xmin, xmax), (ymin, ymax), (zmin, zmax)) or None


@dataclass(frozen=True)
class CamTool:
    number: int
    name: str
    diameter: float
    kind: str = "flat"          # flat, ball, drill, vbit
    flutes: int = 2
    cut_length: float = None    # mm, None when unknown
    # V-bits: the included angle (90 for a 45° chamfer) and the flat at the
    # tip. None when unknown: the bit can't cut a chamfer then.
    tip_angle: float = None
    tip_diameter: float = 0.0

    @property
    def half_angle(self):
        """A V-bit's angle from its axis, in degrees (None if unknown)."""
        return self.tip_angle / 2 if self.tip_angle else None

    @property
    def cone_height(self):
        """How deep a V-bit cuts before its full diameter (mm)."""
        if not self.tip_angle:
            return 0.0
        return max(0.0, (self.diameter - self.tip_diameter) / 2) / math.tan(math.radians(self.tip_angle / 2))

    @property
    def radius(self):
        return self.diameter / 2

    @property
    def label(self):
        return f"T{self.number} · {self.name}"


_FLUTES = re.compile(r"(?<![\w.])(\d)\s*(?:f\b|fl\b|flutes?\b)", re.I)
_WORD_FLUTES = {"single flute": 1, "one flute": 1, "two flute": 2, "double flute": 2,
                "three flute": 3, "four flute": 4}
_CUT_LENGTH = re.compile(r"\b(?:cl|cut(?:ting)?\s*length)\s*[:=]?\s*(\d+(?:\.\d+)?)", re.I)


def tool_from_table(tool, library=None):
    """A CamTool from a tool_table.Tool, or None for a tool ncCam can't use
    (no diameter, or a library bit ncCam doesn't cut with: probe, plasma,
    spot drill). `library`: a tool_library.Library, or None."""
    if tool.diameter <= 0:
        return None
    info = library.cam_info(tool.number) if library is not None else None
    if info is not None:
        kind, flutes, flute_length = info
        if kind is None:
            return None
        tip_angle, tip_diameter = None, 0.0
        if kind == "vbit" and hasattr(library, "cam_tip"):
            tip = library.cam_tip(tool.number)
            if tip is not None:
                tip_angle, tip_diameter = tip
        return CamTool(tool.number, tool.name, float(tool.diameter), kind, flutes, flute_length,
                       _check_tip(tip_angle), max(0.0, min(float(tip_diameter), float(tool.diameter))))
    text = tool.comment or ""
    low = text.lower()
    if "ball" in low:
        kind = "ball"
    elif "drill" in low:
        kind = "drill"
    elif any(w in low for w in ("v-bit", "vbit", "v bit", "chamfer", "engrav")):
        kind = "vbit"
    else:
        kind = "flat"
    flutes = 2
    for words, n in _WORD_FLUTES.items():
        if words in low:
            flutes = n
    match = _FLUTES.search(text)
    if match:
        flutes = max(1, int(match.group(1)))
    match = _CUT_LENGTH.search(text)
    cut_length = float(match.group(1)) if match else None
    tip_angle = None
    if kind == "vbit":
        match = _TIP_ANGLE.search(text) or _TIP_ANGLE.search(tool.name or "")
        tip_angle = _check_tip(float(next(g for g in match.groups() if g))) if match else None
    return CamTool(tool.number, tool.name, float(tool.diameter), kind, flutes, cut_length, tip_angle)


# "90°", "90 deg", "V90", "V-60": a V-bit's included angle in its name.
_TIP_ANGLE = re.compile(r"(?<![\d.])(\d{2,3}(?:\.\d+)?)\s*(?:°|deg\b)|\bv-?\s?(\d{2,3})\b", re.I)


def _check_tip(angle):
    """A usable included angle (10..170°), else None."""
    if angle is None or not math.isfinite(angle) or not 10.0 <= angle <= 170.0:
        return None
    return float(angle)


@dataclass(frozen=True)
class Cutting:
    rpm: int
    feed: float         # mm/min
    plunge: float       # mm/min
    stepdown: float     # mm
    stepover: float     # mm
    allowance: float    # mm left on walls for the finishing pass
    ramp_degrees: float

    def summary(self):
        return f"{self.rpm:,} RPM · {self.feed:,.0f} mm/min · {self.stepdown:.2f} mm per pass"


def cutting(material, tool, quality=DEFAULT_QUALITY, limits=MachineLimits()):
    """Cutting values for `tool` in `material` (a Material or its key)."""
    if isinstance(material, str):
        material = MATERIAL_BY_KEY[material]
    stepover_factor, allowance = _QUALITY.get(quality, _QUALITY[DEFAULT_QUALITY])
    d = tool.diameter
    rpm = material.surface_speed * 1000.0 / (math.pi * d)
    rpm = min(limits.rpm_max, max(limits.rpm_min, rpm))
    chip = material.chip_load_6mm * min(2.0, max(0.3, d / 6.0))
    feed = rpm * tool.flutes * chip
    if feed > limits.max_feed:
        # Slower spindle for the same chip: rubbing heats the tool and burns
        # wood; keep the chip as long as the spindle can go that slow.
        rpm = max(limits.rpm_min, limits.max_feed / (tool.flutes * chip))
        feed = min(limits.max_feed, rpm * tool.flutes * chip)
    feed = max(50.0, feed)
    stepdown = max(0.1, material.depth_factor * d)
    if tool.kind == "drill":
        stepdown = max(0.5, d)          # peck depth
    if tool.cut_length:
        stepdown = min(stepdown, tool.cut_length)
    rpm = int(round(rpm / 100.0) * 100)
    return Cutting(rpm, round(feed), round(feed * 0.3), round(stepdown, 3),
                   round(stepover_factor * d, 3), allowance, material.ramp_degrees)


def finishing_stepover(tool, quality):
    """Stepover of the 3D finishing pass on sloped faces."""
    factor = {"Fast": 0.2, "Balanced": 0.12, "Smooth": 0.06}.get(quality, 0.12)
    return max(0.05, factor * tool.diameter)

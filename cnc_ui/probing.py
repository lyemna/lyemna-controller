# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Probing for the Probe page and the pendant: the settings, the catalog of
probing operations and the MDI calls to the subroutines/lyemna_probe_*.ngc
routines that do the actual moves, plus parsing their results.

The routines report back through (DEBUG, PROBE|op=...|x=...) messages,
which arrive on LinuxCNC's error channel - see parse_result.

Every number sent to LinuxCNC comes from a validated ProbeSettings (finite,
within its field's range), so a call can't carry anything but numbers.
No Qt here, so it's testable on its own (tests/test_probing.py).
"""

import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

SETTINGS_FILE = "probe_settings.json"
# Written into the first [RS274NGC] SUBROUTINE_PATH folder for the
# pendant's Probe Z button (pendant_probe_z.ngc), which has no UI to take
# the settings from.
PENDANT_SETTINGS_SUB = "lyemna_probe_settings"


@dataclass(frozen=True)
class NumberField:
    key: str
    label: str
    unit: str
    minimum: float
    maximum: float
    decimals: int
    help: str


# The numeric settings, in the order the Settings tab lists them.
NUMBER_FIELDS = (
    NumberField("tip_diameter", "Tip diameter", "mm", 0.0, 20.0, 4,
                "Ball diameter of the stylus, as made - the calibration offset corrects it."),
    NumberField("cal_offset", "Probe calibration offset", "mm", -2.0, 2.0, 6,
                "Added to the tip diameter: the effective diameter the probe triggers "
                "at. Calibrate measures it on a ring gauge; 0 = not calibrated."),
    NumberField("search_distance", "Search distance", "mm", 1.0, 200.0, 3,
                "Farthest a probing move travels looking for contact."),
    NumberField("latch_distance", "Latch distance", "mm", 0.2, 10.0, 3,
                "Back-off after the fast touch, before the slow one."),
    NumberField("fast_feed", "Fast feed", "mm/min", 10.0, 2000.0, 1,
                "First, finding touch."),
    NumberField("slow_feed", "Slow feed", "mm/min", 1.0, 500.0, 1,
                "Second, measuring touch - slower is more accurate."),
    NumberField("travel_feed", "Travel feed", "mm/min", 50.0, 5000.0, 1,
                "Moves between touches (stopped on any unexpected contact)."),
    NumberField("xy_clearance", "XY clearance", "mm", 1.0, 100.0, 3,
                "How far outside an edge side touches start."),
    NumberField("z_clearance", "Z clearance", "mm", 1.0, 100.0, 3,
                "Height above the top surface for moves over the part."),
    NumberField("probe_depth", "Probe depth", "mm", 0.5, 50.0, 3,
                "How far below the top surface side touches are made."),
    NumberField("x_size", "Feature X size", "mm", 1.0, 2000.0, 3,
                "Approximate X size of the pocket, slot, boss or web."),
    NumberField("y_size", "Feature Y size", "mm", 1.0, 2000.0, 3,
                "Approximate Y size of the pocket, slot, boss or web."),
    NumberField("ring_diameter", "Ring gauge diameter", "mm", 1.0, 500.0, 4,
                "Exact inside diameter of the calibration ring."),
)
_FIELDS_BY_KEY = {f.key: f for f in NUMBER_FIELDS}


@dataclass(frozen=True)
class ProbeSettings:
    tip_diameter: float = 2.0
    cal_offset: float = 0.0
    search_distance: float = 20.0
    latch_distance: float = 1.5
    fast_feed: float = 200.0
    slow_feed: float = 25.0
    travel_feed: float = 1000.0
    xy_clearance: float = 10.0
    z_clearance: float = 5.0
    probe_depth: float = 3.0
    x_size: float = 50.0
    y_size: float = 50.0
    ring_diameter: float = 20.0
    # Write the result into the active work offset (G10 L20), X/Y and Z
    # separately - off = measure only.
    set_xy: bool = True
    set_z: bool = True

    @property
    def effective_tip(self):
        """The diameter the routines compensate for: tip + calibration offset."""
        return self.tip_diameter + self.cal_offset

    def validated(self):
        """self when every value is usable, otherwise ValueError with a
        message fit to show the operator."""
        for spec in NUMBER_FIELDS:
            value = getattr(self, spec.key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{spec.label} is not a number.")
            if not math.isfinite(value):
                raise ValueError(f"{spec.label} is not a number.")
            if not spec.minimum <= value <= spec.maximum:
                raise ValueError(
                    f"{spec.label} must be between {spec.minimum:g} and "
                    f"{spec.maximum:g} {spec.unit}."
                )
        if not isinstance(self.set_xy, bool) or not isinstance(self.set_z, bool):
            raise ValueError("The work offset switches must be on or off.")
        if self.effective_tip < 0:
            raise ValueError("Tip diameter plus calibration offset must not be negative.")
        if self.slow_feed >= self.fast_feed:
            raise ValueError("Slow feed must be lower than fast feed.")
        if self.latch_distance * 2 >= self.search_distance:
            raise ValueError("Search distance must be more than twice the latch distance.")
        if self.search_distance <= self.xy_clearance:
            raise ValueError("Search distance must be larger than the XY clearance.")
        return self


def field_spec(key):
    return _FIELDS_BY_KEY[key]


def parse_number(spec, text):
    """The float typed into `spec`'s field, or ValueError."""
    try:
        value = float(str(text).strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{spec.label}: “{text}” is not a number.") from None
    if not math.isfinite(value):
        raise ValueError(f"{spec.label}: “{text}” is not a number.")
    return value


# -- persistence -------------------------------------------------------------

def load_settings(path):
    """Settings saved at `path`; defaults when the file is missing. A bad
    file (unreadable, invalid JSON, out-of-range values) also gives the
    defaults, plus the reason as the second item, so it can be reported."""
    path = Path(path)
    if not path.exists():
        return ProbeSettings(), None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        known = {f.name for f in fields(ProbeSettings)}
        settings = replace(ProbeSettings(), **{k: v for k, v in data.items() if k in known})
        return settings.validated(), None
    except (OSError, ValueError, TypeError) as exc:
        return ProbeSettings(), f"{path.name}: {exc} - using the default probe settings"


def _write_atomic(path, text):
    # Write next to the target, then rename over it: a crash or power cut
    # mid-write leaves the old file, never a half-written one.
    path = Path(path)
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


def save_settings(path, settings):
    settings.validated()
    data = {f.name: getattr(settings, f.name) for f in fields(ProbeSettings)}
    _write_atomic(path, json.dumps(data, indent=2) + "\n")


def pendant_settings_text(settings, probe_tool):
    """The lyemna_probe_settings.ngc subroutine: sets the #<_lps_*> globals
    pendant_probe_z.ngc passes to lyemna_probe_z."""
    settings.validated()
    if not isinstance(probe_tool, int) or isinstance(probe_tool, bool) or probe_tool < 1:
        raise ValueError("The probe tool number must be a positive whole number.")
    lines = [
        "; Generated by the Lyemna UI (Probe page settings) - do not edit,",
        "; it is rewritten whenever the probe settings are saved.",
        f"o<{PENDANT_SETTINGS_SUB}> sub",
    ]
    for name, value in zip(_COMMON_ARG_NAMES, _common_values(settings, probe_tool)):
        lines.append(f"  #<_lps_{name}> = {value}")
    lines.append(f"o<{PENDANT_SETTINGS_SUB}> endsub")
    lines.append("M2")
    return "\n".join(lines) + "\n"


def write_pendant_settings(folder, settings, probe_tool):
    path = Path(folder) / f"{PENDANT_SETTINGS_SUB}.ngc"
    _write_atomic(path, pendant_settings_text(settings, probe_tool))
    return path


# -- operations --------------------------------------------------------------

# Front = the operator side of the table = -Y; left = -X.
EDGES, CORNERS_OUT, CORNERS_IN, CENTERS, CALIBRATION = (
    "edges", "outside corners", "inside corners", "centers", "calibration"
)


@dataclass(frozen=True)
class Operation:
    key: str
    title: str
    group: str
    subroutine: str
    # Routine-specific arguments, after the shared ones (see _common_values).
    args: tuple = ()
    # Also passes x_size / y_size (or the ring diameter when calibrating).
    sizes: bool = False
    # Where the probe must be before Start.
    start: str = ""
    # Pictogram for the button: (shape, x direction, y direction).
    picture: tuple = ("", 0, 0)
    # Result keys this operation reports.
    results: tuple = ()
    calibration: bool = False


_ABOVE_CORNER = (
    "Over the part, about the XY clearance in from both edges of the corner, "
    "within the search distance above the top."
)
_INSIDE_CORNER = (
    "In the pocket near the corner, already lowered to measuring depth, "
    "within the search distance of both walls."
)
_BESIDE_EDGE = (
    "Beside the part, lowered to measuring depth, within the search distance "
    "of the edge."
)

OPERATIONS = (
    Operation("edge_left", "Left edge", EDGES, "lyemna_probe_edge", (0, 1),
              start=_BESIDE_EDGE + " Probes toward +X.", picture=("edge", 1, 0), results=("x",)),
    Operation("edge_right", "Right edge", EDGES, "lyemna_probe_edge", (0, -1),
              start=_BESIDE_EDGE + " Probes toward -X.", picture=("edge", -1, 0), results=("x",)),
    Operation("edge_front", "Front edge", EDGES, "lyemna_probe_edge", (1, 1),
              start=_BESIDE_EDGE + " Probes toward +Y.", picture=("edge", 0, 1), results=("y",)),
    Operation("edge_back", "Back edge", EDGES, "lyemna_probe_edge", (1, -1),
              start=_BESIDE_EDGE + " Probes toward -Y.", picture=("edge", 0, -1), results=("y",)),
    Operation("surface_z", "Top surface Z", EDGES, "lyemna_probe_z",
              start="Over the surface, within the search distance above it.",
              picture=("surface", 0, -1), results=("z",)),

    Operation("out_front_left", "Front left", CORNERS_OUT, "lyemna_probe_outside_corner", (1, 1),
              start=_ABOVE_CORNER, picture=("corner_out", 1, 1), results=("x", "y", "z")),
    Operation("out_front_right", "Front right", CORNERS_OUT, "lyemna_probe_outside_corner", (-1, 1),
              start=_ABOVE_CORNER, picture=("corner_out", -1, 1), results=("x", "y", "z")),
    Operation("out_back_left", "Back left", CORNERS_OUT, "lyemna_probe_outside_corner", (1, -1),
              start=_ABOVE_CORNER, picture=("corner_out", 1, -1), results=("x", "y", "z")),
    Operation("out_back_right", "Back right", CORNERS_OUT, "lyemna_probe_outside_corner", (-1, -1),
              start=_ABOVE_CORNER, picture=("corner_out", -1, -1), results=("x", "y", "z")),

    Operation("in_front_left", "Front left", CORNERS_IN, "lyemna_probe_inside_corner", (-1, -1),
              start=_INSIDE_CORNER, picture=("corner_in", -1, -1), results=("x", "y")),
    Operation("in_front_right", "Front right", CORNERS_IN, "lyemna_probe_inside_corner", (1, -1),
              start=_INSIDE_CORNER, picture=("corner_in", 1, -1), results=("x", "y")),
    Operation("in_back_left", "Back left", CORNERS_IN, "lyemna_probe_inside_corner", (-1, 1),
              start=_INSIDE_CORNER, picture=("corner_in", -1, 1), results=("x", "y")),
    Operation("in_back_right", "Back right", CORNERS_IN, "lyemna_probe_inside_corner", (1, 1),
              start=_INSIDE_CORNER, picture=("corner_in", 1, 1), results=("x", "y")),

    Operation("pocket", "Pocket / bore", CENTERS, "lyemna_probe_inside_center", (1, 1), sizes=True,
              start="Near the center of the pocket, lowered to measuring depth.",
              picture=("pocket", 1, 1), results=("x", "y", "width_x", "width_y", "diameter")),
    Operation("slot_x", "Slot X", CENTERS, "lyemna_probe_inside_center", (1, 0), sizes=True,
              start="Near the middle of the slot, lowered to measuring depth.",
              picture=("pocket", 1, 0), results=("x", "width_x")),
    Operation("slot_y", "Slot Y", CENTERS, "lyemna_probe_inside_center", (0, 1), sizes=True,
              start="Near the middle of the slot, lowered to measuring depth.",
              picture=("pocket", 0, 1), results=("y", "width_y")),
    Operation("boss", "Boss", CENTERS, "lyemna_probe_outside_center", (1, 1), sizes=True,
              start="Over the center of the boss, within the search distance above its top.",
              picture=("boss", 1, 1), results=("x", "y", "z", "width_x", "width_y", "diameter")),
    Operation("web_x", "Web X", CENTERS, "lyemna_probe_outside_center", (1, 0), sizes=True,
              start="Over the middle of the web, within the search distance above its top.",
              picture=("boss", 1, 0), results=("x", "z", "width_x")),
    Operation("web_y", "Web Y", CENTERS, "lyemna_probe_outside_center", (0, 1), sizes=True,
              start="Over the middle of the web, within the search distance above its top.",
              picture=("boss", 0, 1), results=("y", "z", "width_y")),

    Operation("calibrate", "Calibrate tip", CALIBRATION, "lyemna_probe_inside_center", (1, 1),
              sizes=True, calibration=True,
              start="Near the center of the ring gauge, lowered to measuring depth.",
              picture=("pocket", 1, 1), results=("x", "y", "width_x", "width_y")),
)
OPERATIONS_BY_KEY = {op.key: op for op in OPERATIONS}

RESULT_LABELS = {
    "x": "X", "y": "Y", "z": "Z",
    "width_x": "Width X", "width_y": "Width Y", "diameter": "Diameter",
}

# Shared arguments #1..#12 of every lyemna_probe_* routine, in order (see
# subroutines/lyemna_probe_begin.ngc). Routine-specific ones follow.
_COMMON_ARG_NAMES = (
    "tip", "search", "latch", "fast", "slow", "travel",
    "xy_clear", "z_clear", "depth", "set_xy", "set_z", "probe_tool",
)


def _fmt(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("not a finite number")
    return f"{value:.4f}"


def _common_values(settings, probe_tool, calibration=False):
    s = settings
    return [
        # Calibration measures the raw trip-point span: no tip compensation
        # and never touches the work offsets.
        _fmt(0.0 if calibration else s.effective_tip),
        _fmt(s.search_distance), _fmt(s.latch_distance),
        _fmt(s.fast_feed), _fmt(s.slow_feed), _fmt(s.travel_feed),
        _fmt(s.xy_clearance), _fmt(s.z_clearance), _fmt(s.probe_depth),
        "0" if calibration or not s.set_xy else "1",
        "0" if calibration or not s.set_z else "1",
        str(int(probe_tool)),
    ]


def build_call(op, settings, probe_tool):
    """The MDI line that runs `op`, e.g. "o<lyemna_probe_edge> call [2.0000] ..."."""
    settings.validated()
    if not isinstance(probe_tool, int) or isinstance(probe_tool, bool) or probe_tool < 1:
        raise ValueError("The probe tool number must be a positive whole number.")
    values = _common_values(settings, probe_tool, op.calibration)
    values += [str(int(a)) for a in op.args]
    if op.sizes:
        if op.calibration:
            values += [_fmt(settings.ring_diameter)] * 2
        else:
            values += [_fmt(settings.x_size), _fmt(settings.y_size)]
    return f"o<{op.subroutine}> call " + " ".join(f"[{v}]" for v in values)


# -- results -----------------------------------------------------------------

@dataclass(frozen=True)
class ProbeResult:
    op: str
    values: dict = field(default_factory=dict)


_RESULT_PREFIX = "PROBE|"
_RESULT_OP = re.compile(r"^op=([a-z_]{1,32})$")
_RESULT_VALUE = re.compile(r"^([a-z_]{1,32})=([-+]?(?:\d+\.?\d*|\.\d+))$")


def is_result_message(text):
    return isinstance(text, str) and text.strip().startswith(_RESULT_PREFIX)


def parse_result(text):
    """The ProbeResult in a routine's "PROBE|op=...|x=1.0|..." message, or
    None when `text` isn't one (or is malformed)."""
    if not is_result_message(text) or len(text) > 512:
        return None
    parts = text.strip()[len(_RESULT_PREFIX):].split("|")
    op_match = _RESULT_OP.match(parts[0].strip())
    if op_match is None:
        return None
    values = {}
    for part in parts[1:]:
        match = _RESULT_VALUE.match(part.strip())
        if match is None:
            return None
        values[match.group(1)] = float(match.group(2))
    return ProbeResult(op_match.group(1), values)


# Two ring-gauge spans further apart than this mean the probe wasn't
# centered or the stylus is bent - not a good calibration.
CALIBRATION_ROUNDNESS_TOLERANCE = 0.05


def calibrated_tip_diameter(ring_diameter, width_x, width_y):
    """Effective tip diameter from a calibration run: the ring's known
    diameter minus the measured trip-point span (the routine runs with a
    zero tip). ValueError when the measurement can't be right."""
    for value in (ring_diameter, width_x, width_y):
        if not math.isfinite(value):
            raise ValueError("The calibration result is not a number.")
    if abs(width_x - width_y) > CALIBRATION_ROUNDNESS_TOLERANCE:
        raise ValueError(
            f"X and Y spans differ by {abs(width_x - width_y):.4f} mm - check the "
            "stylus and the gauge, then calibrate again."
        )
    tip = ring_diameter - (width_x + width_y) / 2
    spec = _FIELDS_BY_KEY["tip_diameter"]
    # A ball at least half the ring's size would leave no room to measure.
    if not 0 < tip <= spec.maximum or tip >= ring_diameter / 2:
        raise ValueError(
            f"Measured tip diameter {tip:.4f} mm is not plausible - check the "
            "ring gauge diameter setting."
        )
    return round(tip, 4)


def calibration_offset(settings, width_x, width_y):
    """The calibration offset a run measured: the effective tip diameter
    (calibrated_tip_diameter) minus the set tip diameter. ValueError when
    the measurement can't be right or the offset is out of range."""
    effective = calibrated_tip_diameter(settings.ring_diameter, width_x, width_y)
    offset = round(effective - settings.tip_diameter, 6)
    spec = _FIELDS_BY_KEY["cal_offset"]
    if not spec.minimum <= offset <= spec.maximum:
        raise ValueError(
            f"Measured offset {offset:+.6f} mm is more than {spec.maximum:g} mm - "
            "check the tip diameter setting."
        )
    return offset

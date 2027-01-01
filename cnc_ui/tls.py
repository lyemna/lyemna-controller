# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tool length sensor (TLS): settings, checks, the MDI calls to
subroutines/lyemna_tls.ngc and parsing its results.

The routine moves over the sensor (machine coordinates), touches it fast,
backs off and touches it slowly, then:
  measure   - tool length = trip Z - sensor reference Z, written to the
              tool table (G10 L1) and active at once when G43 was on;
  calibrate - with a tool of known length in the spindle: sensor reference
              Z = trip Z - that length, sent back to the UI to be saved.
The sensor reference Z is the machine Z the spindle nose (gauge line) is
at when the sensor trips with a zero-length tool, so lengths are absolute
gauge-line lengths.

The routine takes its settings from lyemna_tls_settings.ngc, which the UI
writes from these validated values into the first [RS274NGC]
SUBROUTINE_PATH folder whenever they're saved, and reports back through
(DEBUG, TLS|op=...|...) messages on LinuxCNC's error channel. No Qt here,
so it's testable on its own (tests/test_tls.py).
"""

import json
import math
from dataclasses import dataclass, fields, replace
from pathlib import Path

from .atc import Field, _ngc_value, _write_atomic, parse_number, parse_tagged_event

SETTINGS_FILE = "tls_settings.json"
SETTINGS_SUB = "lyemna_tls_settings"
ROUTINE_SUB = "lyemna_tls"

POSITION, SEARCH, CALIBRATION = "Sensor position", "Search", "Calibration"

# The numeric settings, in the order the Settings dialog lists them.
FIELDS = (
    Field("sensor_x", "Sensor X", "mm", -10000, 10000, 3,
          "Machine X of the sensor's center.", POSITION),
    Field("sensor_y", "Sensor Y", "mm", -10000, 10000, 3,
          "Machine Y of the sensor's center.", POSITION),
    Field("z_safe", "Safe Z", "mm", -10000, 10000, 3,
          "Machine Z for the moves to and from the sensor.", POSITION),
    Field("z_start", "Start Z", "mm", -10000, 10000, 3,
          "Machine Z the search starts from (rapid down to it). The longest "
          "tool must still be above the sensor there.", POSITION),
    Field("search_distance", "Search distance", "mm", 1, 500, 3,
          "Farthest the fast touch travels down from Start Z.", SEARCH),
    Field("latch_distance", "Latch distance", "mm", 0.2, 10, 3,
          "Back-off after the fast touch, before the slow one.", SEARCH),
    Field("fast_feed", "Fast feed", "mm/min", 10, 2000, 1,
          "First touch, finding the sensor.", SEARCH),
    Field("slow_feed", "Slow feed", "mm/min", 1, 500, 1,
          "Second, measuring touch - slower is more accurate.", SEARCH),
    Field("max_length", "Longest tool", "mm", 1, 500, 3,
          "Longest tool expected (gauge line to tip). Longer measurements are "
          "refused, and Start Z must clear the sensor by this much.", SEARCH),
    Field("sensor_z", "Sensor reference Z", "mm", -10000, 10000, 4,
          "Machine Z of the spindle nose when the sensor trips with a "
          "zero-length tool. Set by Calibrate.", CALIBRATION),
)
_FIELDS_BY_KEY = {f.key: f for f in FIELDS}

# On/off settings and their labels.
SWITCHES = (
    ("measure_after_m6", "Measure after tool change",
     "M6 measures every new tool on the sensor (needs a calibrated sensor)."),
)


@dataclass(frozen=True)
class TlsSettings:
    sensor_x: float = 0.0
    sensor_y: float = 0.0
    z_safe: float = 0.0
    z_start: float = 0.0
    search_distance: float = 100.0
    latch_distance: float = 2.0
    fast_feed: float = 300.0
    slow_feed: float = 25.0
    max_length: float = 150.0
    sensor_z: float = 0.0
    # False until Calibrate (or a typed reference Z): measuring is refused.
    calibrated: bool = False
    measure_after_m6: bool = False

    def validated(self, limits=None):
        """self when usable, else ValueError with a message for the
        operator. `limits` ({"X": (min, max), ...}, machine travel) also
        checks that every position the routine visits is reachable."""
        for spec in FIELDS:
            value = getattr(self, spec.key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{spec.label} must be a number.")
            if not math.isfinite(value) or not spec.minimum <= value <= spec.maximum:
                raise ValueError(
                    f"{spec.label} must be between {spec.minimum:g} and {spec.maximum:g}"
                    f"{' ' + spec.unit if spec.unit else ''}."
                )
        for key in ("calibrated",) + tuple(key for key, _l, _h in SWITCHES):
            if not isinstance(getattr(self, key), bool):
                raise ValueError(f"{key} must be on or off.")
        if self.slow_feed >= self.fast_feed:
            raise ValueError("The slow feed must be below the fast feed.")
        if self.latch_distance * 2 >= self.search_distance:
            raise ValueError("The search distance must be more than twice the latch distance.")
        if self.z_start > self.z_safe:
            raise ValueError("Start Z must not be above Safe Z.")
        if self.calibrated and self.z_start < self.sensor_z + self.max_length + self.latch_distance:
            # The rapid down to Start Z would drive the longest tool into
            # the sensor.
            raise ValueError(
                f"Start Z must be at least {self.sensor_z + self.max_length + self.latch_distance:.3f} "
                "(sensor reference Z + longest tool + latch distance), so the "
                "longest tool stays above the sensor."
            )
        if self.measure_after_m6 and not self.calibrated:
            raise ValueError("Calibrate the sensor before turning on Measure after tool change.")
        if limits:
            self._check_limits(limits)
        return self

    def _check_limits(self, limits):
        def inside(axis, value, what):
            low, high = limits.get(axis, (-math.inf, math.inf))
            if not low - 1e-6 <= value <= high + 1e-6:
                raise ValueError(
                    f"{what}: {axis} {value:.3f} is outside the machine travel "
                    f"({low:g} to {high:g})."
                )

        inside("X", self.sensor_x, "Sensor position")
        inside("Y", self.sensor_y, "Sensor position")
        inside("Z", self.z_safe, "Safe Z")
        inside("Z", self.z_start, "Start Z")
        inside("Z", self.z_start - self.search_distance, "Start Z minus the search distance")


def field_spec(key):
    return _FIELDS_BY_KEY[key]


def parse_typed(key, text):
    """The value typed into field `key`, or ValueError."""
    return parse_number(field_spec(key), text)


# -- persistence -------------------------------------------------------------

def load_settings(path):
    """(settings, problem): saved settings, or the defaults plus the reason
    when the file is there but bad (missing alone is not a problem)."""
    path = Path(path)
    if not path.exists():
        return TlsSettings(), None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        known = {f.name for f in fields(TlsSettings)}
        settings = replace(TlsSettings(), **{k: v for k, v in data.items() if k in known})
        return settings.validated(), None
    except (OSError, ValueError, TypeError) as exc:
        # Defaults are uncalibrated: a bad file never measures with a
        # wrong reference.
        return TlsSettings(), f"{path.name}: {exc} - using the default TLS settings (not calibrated)"


def save_settings(path, settings, limits=None):
    settings.validated(limits)
    data = {f.name: getattr(settings, f.name) for f in fields(TlsSettings)}
    _write_atomic(path, json.dumps(data, indent=2) + "\n")


# Fixed header: LinuxCNC remembers where the sub starts in the file, so the
# "sub" line must stay at the same offset when the file is rewritten.
_SETTINGS_HEADER = (
    "; Generated by the Lyemna UI (TLS settings) - do not edit, it is\n"
    "; rewritten whenever the TLS settings are saved. Read by lyemna_tls.ngc.\n"
)


def settings_ngc_text(settings, limits=None):
    settings.validated(limits)
    lines = [f"o<{SETTINGS_SUB}> sub"]
    for f in fields(TlsSettings):
        lines.append(f"  #<_tls_{f.name}> = {_ngc_value(getattr(settings, f.name))}")
    lines += [f"o<{SETTINGS_SUB}> endsub", "M2"]
    return _SETTINGS_HEADER + "\n".join(lines) + "\n"


def write_settings_ngc(folder, settings, limits=None):
    path = Path(folder) / f"{SETTINGS_SUB}.ngc"
    _write_atomic(path, settings_ngc_text(settings, limits))
    return path


# -- MDI calls ---------------------------------------------------------------

MEASURE, CALIBRATE = 0, 1


def measure_call():
    """MDI line measuring the tool in the spindle."""
    return f"o<{ROUTINE_SUB}> call [{MEASURE}]"


def calibrate_call(settings, known_length):
    """MDI line calibrating the sensor with a tool `known_length` long
    (gauge line to tip) in the spindle; ValueError when it can't be."""
    if isinstance(known_length, bool) or not isinstance(known_length, (int, float)):
        raise ValueError("The tool length must be a number.")
    if not math.isfinite(known_length) or not 0 < known_length <= settings.max_length:
        raise ValueError(f"The tool length must be above 0 and at most {settings.max_length:g} mm "
                         "(Longest tool).")
    return f"o<{ROUTINE_SUB}> call [{CALIBRATE}] [{known_length:.4f}]"


def parse_known_length(settings, text):
    """The calibration tool length typed as `text`, or ValueError."""
    raw = str(text).strip().replace(",", ".")
    try:
        length = float(raw)
    except ValueError:
        raise ValueError(f"“{text}” is not a number.") from None
    calibrate_call(settings, length)
    return length


# -- results from the routine -------------------------------------------------

_EVENT_PREFIX = "TLS|"


def is_event_message(text):
    return isinstance(text, str) and text.strip().startswith(_EVENT_PREFIX)


def parse_event(text):
    """The event (atc.AtcEvent: op + values) in a
    "TLS|op=measured|tool=3.000000|length=52.100000" or
    "TLS|op=calibrated|tool=3|length=50|sensor_z=-160.2" message, or None
    when `text` isn't a well-formed one."""
    event = parse_tagged_event(text, _EVENT_PREFIX)
    if event is not None and event.op in ("start", "end"):
        # The routine starts / stops moving (the 3D view's trace colour).
        return event if not event.values else None
    if event is None or event.op not in ("measured", "calibrated"):
        return None
    needed = {"tool", "length"} | ({"sensor_z"} if event.op == "calibrated" else set())
    if not needed <= event.values.keys():
        return None
    return event

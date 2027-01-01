# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Rack ATC (automatic tool changer): settings, checks and the files the
M6 remap (subroutines/lyemna_m6.ngc) reads.

A tool's rack pocket is its tool table pocket (P) when that is 1..pockets;
any other P means the tool isn't in the rack. A new tool takes the first
empty pocket (first_free_pocket). In Automatic mode M6 puts the current
tool back in its pocket and takes the new one out of its pocket; a tool
with no pocket (e.g. the probe, T99) - or every tool in Manual mode - is
changed by hand: the machine stops at the manual change
position and the UI asks the operator to swap it (an "ATC|op=manual|..."
DEBUG message, see parse_event).

The M6 routine takes its settings from lyemna_atc_settings.ngc, which the
UI writes from these validated values into the first [RS274NGC]
SUBROUTINE_PATH folder whenever they're saved, and each tool's pocket from
lyemna_atc_pocket.ngc, written from the tool table whenever it changes. All positions are machine
coordinates (G53). The spindle's drawbar sensors (SpindleSensors, from the
ini's [ATC] section) go into the same settings file; M6 checks them at
every step and aborts with an "ATC|op=fault|..." event (fault_message). No Qt here, so it's testable on its own
(tests/test_atc.py).
"""

import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, fields, replace
from pathlib import Path

SETTINGS_FILE = "atc_settings.json"
SETTINGS_SUB = "lyemna_atc_settings"
POCKET_SUB = "lyemna_atc_pocket"
MAX_POCKETS = 24
# motion.digital-out-NN numbers M62..M65 P accept (num_dio is at most 64).
MAX_OUTPUT = 63


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    unit: str
    minimum: float
    maximum: float
    decimals: int  # 0 = whole number
    help: str
    group: str


RACK, MOVES, TIMING, MANUAL, OUTPUTS = "Rack", "Moves", "Timing", "Manual change", "Outputs"

# The numeric settings, in the order the Settings dialog lists them.
FIELDS = (
    Field("pockets", "Pockets", "", 1, MAX_POCKETS, 0,
          "Pockets in the rack. A tool whose table pocket is outside 1..Pockets is "
          "changed by hand.", RACK),
    Field("p1_x", "Pocket 1 X", "mm", -10000, 10000, 3, "Machine X of pocket 1's center.", RACK),
    Field("p1_y", "Pocket 1 Y", "mm", -10000, 10000, 3, "Machine Y of pocket 1's center.", RACK),
    Field("pitch_x", "Pitch X", "mm", -1000, 1000, 3,
          "X from one pocket to the next (negative = toward -X).", RACK),
    Field("pitch_y", "Pitch Y", "mm", -1000, 1000, 3,
          "Y from one pocket to the next (0 for a rack along X).", RACK),
    Field("z_engage", "Pocket Z", "mm", -10000, 10000, 3,
          "Machine Z where the tool holder sits in its pocket.", MOVES),
    Field("z_safe", "Safe Z", "mm", -10000, 10000, 3,
          "Machine Z for moves over the rack with a tool in the spindle.", MOVES),
    Field("z_clear", "Slow zone", "mm", 0, 100, 3,
          "Last part of the way down to Pocket Z, at the engage feed.", MOVES),
    Field("slide_y", "Slide-out Y", "mm", -200, 200, 3,
          "Fork racks: Y the holder slides out of its fork. 0 = lifts straight up.", MOVES),
    Field("engage_feed", "Engage feed", "mm/min", 50, 5000, 1,
          "Feed into and out of the pocket.", MOVES),
    Field("spindle_stop_time", "Spindle stop wait", "s", 0, 60, 1,
          "Wait after M5 when the spindle was turning.", TIMING),
    Field("unclamp_time", "Unclamp wait", "s", 0, 10, 2, "Wait for the drawbar to open.", TIMING),
    Field("clamp_time", "Clamp wait", "s", 0, 10, 2, "Wait for the drawbar to close.", TIMING),
    Field("rack_time", "Rack move wait", "s", 0, 10, 2,
          "Wait for the rack to extend or retract.", TIMING),
    Field("change_x", "Change X", "mm", -10000, 10000, 3,
          "Machine X for a manual change (with Go to change position on).", MANUAL),
    Field("change_y", "Change Y", "mm", -10000, 10000, 3,
          "Machine Y for a manual change (with Go to change position on).", MANUAL),
    Field("change_z", "Change Z", "mm", -10000, 10000, 3,
          "Machine Z for a manual change - high enough to reach the tool.", MANUAL),
    Field("clamp_output", "Unclamp output", "", 0, MAX_OUTPUT, 0,
          "motion.digital-out number of the drawbar (unclamp) valve.", OUTPUTS),
    Field("rack_output", "Rack output", "", 0, MAX_OUTPUT, 0,
          "motion.digital-out number of the rack extend valve.", OUTPUTS),
    Field("dedust_output", "Dedust output", "", 0, MAX_OUTPUT, 0,
          "motion.digital-out number of the cone-cleaning air blast.", OUTPUTS),
)
_FIELDS_BY_KEY = {f.key: f for f in FIELDS}

# On/off settings and their labels.
SWITCHES = (
    ("auto", "Automatic tool change", "Off = every tool is changed by hand."),
    ("use_rack", "Rack moves out", "The rack extends (rack output) for a change."),
    ("use_dedust", "Dedust air", "Blow the spindle cone while unclamped."),
    ("manual_goto", "Go to change position", "Off = a manual change happens where Z lifts."),
)


@dataclass(frozen=True)
class AtcSettings:
    # Manual until the rack is set up: an untaught rack must never move.
    auto: bool = False
    pockets: int = 12
    p1_x: float = 0.0
    p1_y: float = 0.0
    pitch_x: float = 0.0
    pitch_y: float = 0.0
    z_engage: float = -100.0
    z_safe: float = 0.0
    z_clear: float = 10.0
    slide_y: float = 0.0
    engage_feed: float = 1000.0
    spindle_stop_time: float = 3.0
    unclamp_time: float = 0.5
    clamp_time: float = 0.5
    rack_time: float = 1.5
    change_x: float = 250.0
    change_y: float = -400.0
    change_z: float = 0.0
    # Lyemna R1325 wiring (EL7_machine.hal): DO2 drawbar, DO3 rack, DO4 dedust.
    clamp_output: int = 2
    rack_output: int = 3
    dedust_output: int = 4
    use_rack: bool = True
    use_dedust: bool = True
    manual_goto: bool = False

    def pocket_position(self, pocket):
        """Machine (x, y) of `pocket` (1-based)."""
        if not 1 <= pocket <= self.pockets:
            raise ValueError(f"Pocket {pocket} is not in the rack (1..{self.pockets}).")
        return (self.p1_x + (pocket - 1) * self.pitch_x,
                self.p1_y + (pocket - 1) * self.pitch_y)

    def is_rack_pocket(self, pocket):
        return 1 <= pocket <= self.pockets

    def in_rack(self, pocket):
        """M6 changes a tool with table pocket `pocket` through the rack."""
        return self.auto and self.is_rack_pocket(pocket)

    def rack_taught(self):
        return self.pockets == 1 or abs(self.pitch_x) + abs(self.pitch_y) >= 1.0

    def validated(self, limits=None):
        """self when usable, else ValueError with a message for the
        operator. `limits` ({"X": (min, max), ...}, machine travel) also
        checks that every position the routine will visit is reachable."""
        for spec in FIELDS:
            value = getattr(self, spec.key)
            whole = spec.decimals == 0
            if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)):
                raise ValueError(f"{spec.label} must be a {'whole ' if whole else ''}number.")
            if not math.isfinite(value) or not spec.minimum <= value <= spec.maximum:
                raise ValueError(
                    f"{spec.label} must be between {spec.minimum:g} and {spec.maximum:g}"
                    f"{' ' + spec.unit if spec.unit else ''}."
                )
        for key, label, _help in SWITCHES:
            if not isinstance(getattr(self, key), bool):
                raise ValueError(f"{label} must be on or off.")
        outputs = [self.clamp_output]
        outputs += [self.rack_output] if self.use_rack else []
        outputs += [self.dedust_output] if self.use_dedust else []
        if len(set(outputs)) != len(outputs):
            raise ValueError("The unclamp, rack and dedust outputs must be different.")
        if self.auto:
            if not self.rack_taught():
                raise ValueError(
                    "Set the rack up first (pocket 1 position and pitch) - "
                    "Automatic stays off until then."
                )
            if self.z_engage + self.z_clear >= self.z_safe:
                raise ValueError("Safe Z must be above Pocket Z plus the slow zone.")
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

        inside("Z", self.z_safe, "Safe Z")
        if self.auto:
            inside("Z", self.z_engage, "Pocket Z")
            for pocket in (1, self.pockets):
                x, y = self.pocket_position(pocket)
                inside("X", x, f"Pocket {pocket}")
                inside("Y", y, f"Pocket {pocket}")
                inside("Y", y + self.slide_y, f"Pocket {pocket} slide-out")
        if self.manual_goto:
            inside("X", self.change_x, "Manual change position")
            inside("Y", self.change_y, "Manual change position")
        inside("Z", self.change_z, "Change Z")


def field_spec(key):
    return _FIELDS_BY_KEY[key]


def parse_number(spec, text):
    """The value typed into `spec`'s field (int for whole-number fields),
    or ValueError."""
    raw = str(text).strip().replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{spec.label}: “{text}” is not a number.") from None
    if not math.isfinite(value):
        raise ValueError(f"{spec.label}: “{text}” is not a number.")
    if spec.decimals == 0:
        if value != int(value):
            raise ValueError(f"{spec.label} must be a whole number.")
        value = int(value)
    if not spec.minimum <= value <= spec.maximum:
        raise ValueError(f"Between {spec.minimum:g} and {spec.maximum:g}"
                         f"{' ' + spec.unit if spec.unit else ''}.")
    return value


# -- persistence -------------------------------------------------------------

def load_settings(path):
    """(settings, problem): saved settings, or the defaults plus the reason
    when the file is missing-but-bad (missing alone is not a problem)."""
    path = Path(path)
    if not path.exists():
        return AtcSettings(), None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        known = {f.name for f in fields(AtcSettings)}
        settings = replace(AtcSettings(), **{k: v for k, v in data.items() if k in known})
        return settings.validated(), None
    except (OSError, ValueError, TypeError) as exc:
        # Defaults are Manual mode: a bad file never leaves the rack armed.
        return AtcSettings(), f"{path.name}: {exc} - using the default ATC settings (Manual)"


def _write_atomic(path, text):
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


def save_settings(path, settings, limits=None):
    settings.validated(limits)
    data = {f.name: getattr(settings, f.name) for f in fields(AtcSettings)}
    _write_atomic(path, json.dumps(data, indent=2) + "\n")


def _ngc_value(value):
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        raise ValueError("not a finite number")
    return f"{value:.4f}"


# Fixed header: LinuxCNC remembers where the sub starts in the file, so the
# "sub" line must stay at the same offset when the file is rewritten.
_SETTINGS_HEADER = (
    "; Generated by the Lyemna UI (ATC settings) - do not edit, it is\n"
    "; rewritten whenever the ATC settings are saved. Read by lyemna_m6.ngc.\n"
)


def settings_ngc_text(settings, limits=None, sensors=None):
    settings.validated(limits)
    sensors = (sensors or NO_SENSORS).validated()
    lines = [f"o<{SETTINGS_SUB}> sub"]
    for f in fields(AtcSettings):
        lines.append(f"  #<_atc_{f.name}> = {_ngc_value(getattr(settings, f.name))}")
    for f in fields(SpindleSensors):
        lines.append(f"  #<_atc_sensor_{f.name}> = {_ngc_value(getattr(sensors, f.name))}")
    lines += [f"o<{SETTINGS_SUB}> endsub", "M2"]
    return _SETTINGS_HEADER + "\n".join(lines) + "\n"


def write_settings_ngc(folder, settings, limits=None, sensors=None):
    path = Path(folder) / f"{SETTINGS_SUB}.ngc"
    _write_atomic(path, settings_ngc_text(settings, limits, sensors))
    return path


# -- spindle sensors -----------------------------------------------------------
#
# The drawbar's proximity switches, read by M6 through M66 (motion.digital-
# in-NN). They are wiring, not taught values, so they come from the ini's
# [ATC] section (the sim and the machine share atc_settings.json but not
# their wiring). EL7_machine.hal turns the raw inputs into "drawbar open"
# and "clamped on a tool"; see docs/dev/atc.md.

ATC_SECTION = "ATC"


@dataclass(frozen=True)
class SpindleSensors:
    # motion.digital-in number, -1 = not wired (nothing checked).
    drawbar: int = -1  # ON while the drawbar is open (tool released)
    tool: int = -1  # ON while the drawbar is clamped on a tool holder
    timeout: float = 2.0  # s M6 waits for the expected state

    @property
    def any(self):
        return self.drawbar >= 0 or self.tool >= 0

    def validated(self):
        for name in ("drawbar", "tool"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not -1 <= value <= MAX_OUTPUT:
                raise ValueError(f"{name} sensor input must be -1 (none) or 0..{MAX_OUTPUT}.")
        if self.drawbar >= 0 and self.drawbar == self.tool:
            raise ValueError("The drawbar and tool sensors must use different inputs.")
        if isinstance(self.timeout, bool) or not isinstance(self.timeout, (int, float)) \
                or not math.isfinite(self.timeout) or not 0.1 <= self.timeout <= 30:
            raise ValueError("SENSOR_TIMEOUT must be between 0.1 and 30 s.")
        return self


NO_SENSORS = SpindleSensors()
_SENSOR_KEYS = (
    ("drawbar", "DRAWBAR_SENSOR_INPUT"),
    ("tool", "TOOL_SENSOR_INPUT"),
    ("timeout", "SENSOR_TIMEOUT"),
)


def parse_sensors(read):
    """(SpindleSensors, problem) from the [ATC] section; `read(key)` gives
    the raw value or None. Unset keys mean "not wired". A malformed value
    gives NO_SENSORS and a problem: the caller must then keep the rack in
    Manual, because the machine was meant to have these checks."""
    values = {}
    try:
        for name, key in _SENSOR_KEYS:
            raw = read(key)
            if raw is None or not str(raw).strip():
                continue
            text = str(raw).strip()
            if name == "timeout":
                values[name] = float(text)
            else:
                if not re.fullmatch(r"-?\d{1,3}", text):
                    raise ValueError(f"[{ATC_SECTION}] {key} = {text!r} is not a whole number")
                values[name] = int(text)
        return SpindleSensors(**values).validated(), None
    except ValueError as exc:
        return NO_SENSORS, f"[{ATC_SECTION}] spindle sensors: {exc}"


# Where lyemna_atc_check.ngc found the spindle in the wrong state ("where="
# in its fault event), what it expected ("expect=") and which sensor said
# otherwise ("sensor=").
EXPECT_OPEN, EXPECT_TOOL, EXPECT_EMPTY = 1, 2, 3
SENSOR_DRAWBAR, SENSOR_TOOL = 1, 2
WHERE_START, WHERE_DROP, WHERE_AFTER_DROP, WHERE_PICK_OPEN, WHERE_PICK, WHERE_MANUAL = range(1, 7)


def fault_message(values):
    """The operator's explanation of an "ATC|op=fault|..." event: what was
    wrong, where the machine stopped, and how to recover."""
    where = values.get("where", 0)
    sensor = values.get("sensor", 0)
    expect = values.get("expect", 0)
    tool = values.get("tool", 0) or 0
    pocket = values.get("pocket", 0) or 0
    tool_text = f"T{tool}" if tool > 0 else "no tool"

    if where == WHERE_START:
        if sensor == SENSOR_DRAWBAR:
            return ("The drawbar is open (drawbar sensor on) at the start of the tool "
                    "change. Nothing moved toward the rack.\n\nCheck the air supply, "
                    "the drawbar valve and the Unclamp button, then try again.")
        if tool > 0:
            return (f"The controller has {tool_text} in the spindle, but the tool sensor "
                    "sees no clamped tool. Nothing moved toward the rack.\n\n"
                    "If the tool is already in its pocket, tell the controller the "
                    "spindle is empty (ATC page › Spindle is empty, or M61 Q0). "
                    "Otherwise check the tool sensor.")
        return ("A tool is clamped in the spindle, but the controller thinks the spindle "
                "is empty (T0). Going to the rack now would crash it into a holder. "
                "Nothing moved toward the rack.\n\nTake the tool out by hand (Unclamp "
                "button), or tell the controller which tool it is (ATC page › Tool in "
                "spindle is…, or M61 Q<n>), then try again.")
    if where == WHERE_DROP:
        return (f"The drawbar did not open in pocket {pocket}. The machine stopped with "
                "the tool in the fork: lifting now would pull the rack.\n\n"
                "Check the air pressure (0.6 MPa for the drawbar) and the drawbar valve. "
                "Open the drawbar with the Unclamp button, lift Z, then tell the "
                "controller the spindle is empty (M61 Q0).")
    if where == WHERE_AFTER_DROP:
        if sensor == SENSOR_DRAWBAR:
            return (f"The drawbar did not close after putting the tool back in pocket "
                    f"{pocket}. Stopped above the rack.\n\nCheck the drawbar valve.")
        return (f"A tool is still in the spindle after putting it back in pocket {pocket} "
                "(stuck in the taper?). Stopped above the rack before the next pocket.\n\n"
                "Take the tool out by hand, clean the taper and check the pocket.")
    if where == WHERE_PICK_OPEN:
        return (f"The drawbar did not open above pocket {pocket}. Stopped before going "
                "down: a closed drawbar would hit the holder.\n\n"
                "Check the air pressure and the drawbar valve.")
    if where == WHERE_PICK:
        if sensor == SENSOR_DRAWBAR:
            return (f"The drawbar did not close on the tool in pocket {pocket}. Stopped in "
                    "the pocket before sliding out: the holder is loose.\n\n"
                    "Check the drawbar valve, then lift Z by hand with care.")
        return (f"No tool was clamped from pocket {pocket} ({tool_text}): the pocket is "
                "empty or the holder is not seated. Stopped in the pocket before sliding "
                "out.\n\nCheck the rack and the tool table's pocket numbers. The "
                "controller still has the previous tool: set it with M61 Q0 when the "
                "spindle is empty.")
    if where == WHERE_MANUAL:
        if sensor == SENSOR_DRAWBAR:
            return ("The drawbar is still open after the manual change. Release the "
                    "Unclamp button with the tool seated, then run the change again.")
        if expect == EXPECT_TOOL:
            return (f"After the manual change the spindle should hold {tool_text}, but "
                    "the tool sensor sees no clamped tool.\n\nSeat the holder, clamp, "
                    "and run the change again.")
        return ("After the manual change the spindle should be empty, but a tool is "
                "clamped.\n\nTake it out, then run the change again.")
    return "The spindle sensors do not show what the tool change expected."


# -- which tool is in which pocket --------------------------------------------

def rack_tools(tools, pockets):
    """{pocket: tool} for the tools whose table pocket is in the rack."""
    return {t.pocket: t for t in tools if 1 <= t.pocket <= pockets}


def first_free_pocket(tools, pockets):
    """The first rack pocket no tool uses, or None when the rack is full."""
    used = {t.pocket for t in tools}
    return next((p for p in range(1, pockets + 1) if p not in used), None)


def first_hand_pocket(tools, pockets):
    """A table pocket outside the rack (above it) no tool uses - for a
    tool taken off the rack, keeping every pocket number unique."""
    used = {t.pocket for t in tools}
    return next(p for p in range(pockets + 1, pockets + 2 + len(tools)) if p not in used)


_POCKET_HEADER = (
    "; Generated by the Lyemna UI from the tool table - do not edit, it is\n"
    "; rewritten whenever the tool table or the rack size changes. Read by\n"
    "; lyemna_m6.ngc: returns tool #1's rack pocket, 0 = not in the rack.\n"
)


def pocket_ngc_text(tools, pockets):
    lines = [f"o<{POCKET_SUB}> sub"]
    for i, (pocket, tool) in enumerate(sorted(rack_tools(tools, pockets).items())):
        label = 100 + i
        lines += [
            f"  o{label} if [#1 EQ {int(tool.number)}]",
            f"    o<{POCKET_SUB}> return [{int(pocket)}]",
            f"  o{label} endif",
        ]
    lines += [f"o<{POCKET_SUB}> endsub [0]", "M2"]
    return _POCKET_HEADER + "\n".join(lines) + "\n"


def write_pocket_ngc(folder, tools, pockets):
    path = Path(folder) / f"{POCKET_SUB}.ngc"
    _write_atomic(path, pocket_ngc_text(tools, pockets))
    return path


# -- events from the M6 routine ----------------------------------------------

@dataclass(frozen=True)
class AtcEvent:
    op: str
    values: dict


_EVENT_PREFIX = "ATC|"
_EVENT_OP = re.compile(r"^op=([a-z_]{1,32})$")
_EVENT_VALUE = re.compile(r"^([a-z_]{1,32})=([-+]?\d+(?:\.\d*)?)$")


def is_event_message(text):
    return isinstance(text, str) and text.strip().startswith(_EVENT_PREFIX)


def parse_event(text):
    """The AtcEvent in an "ATC|op=manual|remove=3.000000|insert=5.000000"
    message, or None when `text` isn't a well-formed one."""
    return parse_tagged_event(text, _EVENT_PREFIX)


def parse_tagged_event(text, prefix):
    """parse_event for any "<prefix>op=...|name=number..." message (also
    the TLS routine's, see tls.py)."""
    if not isinstance(text, str) or not text.strip().startswith(prefix) or len(text) > 256:
        return None
    parts = text.strip()[len(prefix):].split("|")
    op = _EVENT_OP.match(parts[0].strip())
    if op is None:
        return None
    values = {}
    for part in parts[1:]:
        match = _EVENT_VALUE.match(part.strip())
        if match is None:
            return None
        number = float(match.group(2))
        values[match.group(1)] = int(number) if number == int(number) else number
    return AtcEvent(op.group(1), values)

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Bridge between the Qt UI and a real LinuxCNC instance.

Launches `linuxcnc <ini>` as a subprocess (using the "dummy" display, which
just waits on stdin - see lyemna_sim.ini) and talks to it through the real
`linuxcnc` Python module's three NML channels: stat(), command(), and
error_channel(). All public methods swallow `linuxcnc.error` (a transport-
level failure, e.g. a stale/broken NML channel) and re-emit it via
errorReceived instead of raising into a Qt slot, since an uncaught exception
there crashes the whole app (PySide6 wraps it as "Error calling Python
override of ...").

When the `linuxcnc` Python module itself isn't installed (e.g. developing
the UI on a plain Windows/Mac machine with no LinuxCNC host to connect to),
launch() falls back to an in-process simulation instead of raising: jog,
home, zero, and MDI calls update a simulated (x, y, z) position that's
still emitted via the normal positionChanged signal, and estop/machine_on/
machine_off track simulated state emitted via estopChanged/machineOnChanged
- so the UI (position readout, jogging, E-Stop/power toggles) is
exercisable without real hardware. On an actual LinuxCNC host this fallback
never activates - launch() uses the real module exactly as before.
"""

import configparser
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .atc import is_event_message as is_atc_event
from .atc import parse_event as parse_atc_event
from .resume import MachineState, ResumeError, remapped_codes
from .probing import is_result_message as is_probe_result
from .probing import parse_result as parse_probe_result
from .tls import is_event_message as is_tls_event
from .tls import parse_event as parse_tls_event
from .tool_table import parse_line as parse_tool_line

try:
    import linuxcnc
except ImportError:  # pragma: no cover - only importable on a LinuxCNC host
    linuxcnc = None

try:
    import hal
except ImportError:  # pragma: no cover - only importable on a LinuxCNC host
    hal = None

# At most this many signals are read for the HAL page's live values.
_HAL_SIGNALS_LIMIT = 5000
# hal.get_info_signals TYPE codes (hal.HAL_BIT ...), fixed by HAL.
_HAL_BIT, _HAL_FLOAT, _HAL_S32, _HAL_U32 = 1, 2, 3, 4


def format_hal_value(kind, value):
    """A signal's value as halcmd shows it (TRUE / FALSE, a float to 7
    significant digits, an integer), so the fast reads and the halcmd
    snapshot give the same text."""
    try:
        if kind == _HAL_BIT:
            return "TRUE" if value else "FALSE"
        if kind in (_HAL_S32, _HAL_U32) or isinstance(value, bool):
            return str(int(value))
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            return str(number)
        return f"{number:.7g}"
    except (TypeError, ValueError, OverflowError):
        return "?"


# HAL pin for actual spindle speed feedback (revolutions per second).
# Overridable with [DISPLAY] SPINDLE_SPEED_PIN; spindle load has no standard
# pin, so it's only shown when [DISPLAY] SPINDLE_LOAD_PIN names one (0-100%).
_DEFAULT_SPINDLE_SPEED_PIN = "spindle.0.speed-in"
# What motion tells the drive (rpm, override and limits applied). The
# fallback "actual" speed on an open-loop spindle (0-10 V drive with no
# encoder), where speed-in is left unconnected and would always read 0.
_SPINDLE_SPEED_OUT_PIN = "spindle.0.speed-out"


def commanded_spindle_speed(motion_speed, interp_speed, spindle_on):
    """S to show, in rpm (>= 0). While the spindle turns, motion's speed
    (stat.spindle[0]['speed']): it changes when the S line actually runs.
    The interpreter's S (stat.settings[2]) reads ahead of the moves, so in
    a program it can show an S that is still lines away. Spindle off: the
    modal S, the speed the next M3/M4 would use."""
    try:
        motion = abs(float(motion_speed))
    except (TypeError, ValueError):
        motion = 0.0
    if spindle_on and motion > 0.0:
        return motion
    try:
        interp = abs(float(interp_speed))
    except (TypeError, ValueError):
        return 0.0
    return interp if interp == interp else 0.0  # NaN guard


def actual_spindle_rpm(feedback_rps, feedback_wired, commanded_rpm, spindle_on):
    """Actual rpm (>= 0), or -1 when unknown. The feedback pin (rev/s) when
    a signal drives it; otherwise what is commanded to the drive, which is
    all an open-loop spindle can tell; 0 while it is off."""
    if feedback_wired and feedback_rps is not None:
        return abs(feedback_rps) * 60.0
    if not spindle_on:
        return 0.0
    if commanded_rpm is None:
        return -1.0
    return abs(commanded_rpm)

DEFAULT_PROBE_PIN = "motion.probe-input"
# HAL names: component.pin with letters, digits, '.', '_' and '-'.
_HAL_PIN_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,63}$")


def parse_probe_pin(value):
    """[DISPLAY] PROBE_PIN: unset/blank = motion.probe-input; a malformed
    name = None (no probe), so a typo can't be taken for a probe."""
    value = (value or "").strip()
    if not value:
        return DEFAULT_PROBE_PIN
    return value if _HAL_PIN_RE.match(value) else None


def parse_tls_pin(value):
    """[DISPLAY] TLS_PIN: unset/blank or malformed = None (no TLS). No
    default pin: a machine without a sensor simply leaves it out."""
    value = (value or "").strip()
    return value if value and _HAL_PIN_RE.match(value) else None


def parse_probe_installed(value):
    """[DISPLAY] PROBE_INSTALLED / TLS_INSTALLED: YES/NO force it
    (True/False); unset, AUTO or anything else = None, detect from HAL."""
    value = (value or "").strip().upper()
    if value in ("YES", "TRUE", "1"):
        return True
    if value in ("NO", "FALSE", "0"):
        return False
    return None

log = logging.getLogger(__name__)

# Every axis letter LinuxCNC's NML fields can carry, in their fixed wire
# order - stat.actual_position/stat.homed/etc. are always 9-element
# arrays in this order regardless of how many the machine actually has
# configured (see [TRAJ]COORDINATES, read at launch into self.axes).
AXES = ("X", "Y", "Z", "A", "B", "C", "U", "V", "W")
# The 3 linear axes the 3D viewport/DRO/Work-Machine-DTG table render -
# those stay fixed-arity X/Y/Z signals (positionChanged, homedChanged,
# ...) since the 3D scene has no way to render a rotary/extra axis
# anyway. Any axis beyond these three is an "extra" axis, handled
# generically through extraPositionChanged/extraHomedChanged instead.
_XYZ = ("X", "Y", "Z")

_STARTUP_TIMEOUT = 10.0
# task_state values of a running task (0 until task has reported in).
_TASK_STATES = (
    (linuxcnc.STATE_ESTOP, linuxcnc.STATE_ESTOP_RESET, linuxcnc.STATE_OFF, linuxcnc.STATE_ON)
    if linuxcnc is not None
    else ()
)
_STARTUP_GRACE_S = 2.5
_ATTACH_GRACE_S = 0.5
_POLL_INTERVAL_MS = 100
# How long a simulated Home takes (see home()).
_SIM_HOMING_MS = 1500
# Digital outputs in the simulation - as many as the machine's num_dio.
_SIM_DIGITAL_OUTPUTS = 6

# The linuxcnc bindings are meant to raise linuxcnc.error for a transient
# NML failure (e.g. the channel isn't up yet), but on this build they
# sometimes surface as a bare SystemError instead - treat both as the same
# "not ready / transient" condition rather than crashing the poll loop.
_TRANSIENT_ERRORS = (linuxcnc.error, SystemError) if linuxcnc else ()

# stat.program_units: the active G-code units, as a CANON_UNITS enum value
# (see canon.hh) - which can differ from the machine's native
# [TRAJ]LINEAR_UNITS when a program switches with G20/G21, so this is what
# should show in the UI since it reflects what's actually being commanded
# right now. This build's linuxcnc module doesn't expose the
# linuxcnc.CANON_UNITS_* names (checked via dir(linuxcnc) - none of them
# exist here), so the numeric values from the enum are used directly; they
# are a stable part of the NML wire protocol, not an implementation detail.
_UNITS_BY_CANON = {1: "in", 2: "mm", 3: "cm"}

# stat.g5x_index: 1-9 for G54-G59.3 (1=G54 .. 6=G59, 7=G59.1, 8=G59.2,
# 9=G59.3) - the standard NML numbering, not zero-based.
WORKSPACES = ("G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3")

# There's no real machine offset table to read in simulated mode (that
# lives in a .var file on an actual LinuxCNC host) - each workspace gets a
# distinct, deterministic synthetic offset so switching G54/G55/... visibly
# moves the simulated g5x_offset. They start at the table's front-left
# corner (X min, Y min - see _sim_offsets_from), the usual router work
# zero, so a program drawn in +X/+Y lands on the table, then step 60 units.
_SIM_WORKSPACE_STEP = 60.0
# Optional per-workspace overrides for those simulated offsets, next to the
# ini - for development/testing; see _read_dev_workspaces.
_DEV_WORKSPACES_FILE = "dev_workspaces.ini"


_HAL_TYPES = ("bit", "float", "s32", "u32", "s64", "u64", "port")
_HAL_DIRS = {"IN": "in", "OUT": "out", "I/O": "io"}


def parse_hal_snapshot(pin_text, sig_text):
    """`halcmd -s show pin` and `show sig` output -> {"pins": {name: (type,
    dir, value, signal)}, "signals": {name: value}}. Pin lines are
    `owner type dir value name [arrow signal]`; signal lines `type value
    name ...`. Lines that don't fit are skipped."""
    pins, signals, owners = {}, {}, {}
    for line in pin_text.splitlines():
        words = line.split()
        at = next((i for i, w in enumerate(words[:3]) if w in _HAL_TYPES), None)
        if at is None or len(words) < at + 4 or words[at + 1] not in _HAL_DIRS:
            continue
        kind, direction, value, name = words[at], _HAL_DIRS[words[at + 1]], words[at + 2], words[at + 3]
        signal = words[at + 5] if len(words) > at + 5 and words[at + 4] in ("==>", "<==", "<=>") else None
        if len(name) <= 200:
            pins[name] = (kind, direction, value, signal)
            if at > 0:
                owners[name] = words[at - 1]
    for line in sig_text.splitlines():
        words = line.split()
        if len(words) >= 3 and words[0] in _HAL_TYPES and len(words[2]) <= 200:
            signals[words[2]] = words[1]
    return {"pins": pins, "signals": signals, "owners": owners}


def parse_hal_extras(param_text, comp_text, funct_text, thread_text):
    """The rest of a full snapshot: `halcmd -s show param` (owner type
    RO/RW value name), `show comp` (id RT/User name [pid] state), `show
    funct` (owner addr arg FP users name) and `show thread` (a "period FP
    name ( time, max )" line, then "n function" lines)."""
    params, param_owners, comps, functs, threads = {}, {}, {}, {}, {}
    for line in param_text.splitlines():
        words = line.split()
        at = next((i for i, w in enumerate(words[:3]) if w in _HAL_TYPES), None)
        if at is None or len(words) < at + 4 or words[at + 1] not in ("RO", "RW"):
            continue
        name = words[at + 3]
        if len(name) <= 200:
            params[name] = (words[at], words[at + 1].lower(), words[at + 2])
            if at > 0:
                param_owners[name] = words[at - 1]
    for line in comp_text.splitlines():
        words = line.split()
        if len(words) >= 3 and words[0].isdigit() and words[1] in ("RT", "User") and len(words[2]) <= 200:
            comps[words[2]] = (words[1], words[-1] if len(words) > 3 else "")
    for line in funct_text.splitlines():
        words = line.split()
        if len(words) >= 6 and words[0].isdigit() and words[-2].isdigit() and len(words[-1]) <= 200:
            functs[words[-1]] = int(words[-2])
    current = None
    for line in thread_text.splitlines():
        words = line.split()
        if "(" in words:
            head = words[:words.index("(")]
            if len(head) >= 3 and head[0].isdigit():
                current = head[-1]
                threads[current] = (int(head[0]), [])
        elif current and len(words) == 2 and words[0].isdigit():
            threads[current][1].append(words[1])
    return {"params": params, "param_owners": param_owners, "comps": comps,
            "functs": functs, "threads": threads}


def _sim_offsets_from(x_corner, y_corner):
    return {
        name: (
            x_corner + (i % 3) * _SIM_WORKSPACE_STEP,
            y_corner + (i // 3) * _SIM_WORKSPACE_STEP,
            0.0,
        )
        for i, name in enumerate(WORKSPACES)
    }


def _axis_joints_from(kinematics):
    # {axis letter: joint numbers} from [KINS]KINEMATICS' trivkins
    # coordinates= - joint n drives the n-th letter, so a gantry's
    # "coordinates=XYYZ" gives Y = (1, 2) and Z = (3,). {} when there's no
    # coordinates= word: trivkins' default is then one joint per axis in
    # AXES order (joint n = AXES[n]), which _joints_for falls back to.
    letters = ""
    for word in (kinematics or "").split():
        key, _, value = word.partition("=")
        if key.strip().lower() == "coordinates":
            letters = value.strip().upper()
    joints = {}
    for joint, axis in enumerate(letters):
        joints.setdefault(axis, []).append(joint)
    return {axis: tuple(numbers) for axis, numbers in joints.items()}


def _joint_names(axis_joints, count):
    # Display name per joint: its axis letter, numbered on a gantry
    # ("X", "Y1", "Y2", "Z" for XYYZ).
    names = [AXES[n] if n < len(AXES) else f"J{n}" for n in range(count)]
    for axis, joints in axis_joints.items():
        for i, joint in enumerate(joints):
            if joint < count:
                names[joint] = f"{axis}{i + 1}" if len(joints) > 1 else axis
    return tuple(names)


class LinuxCNCBridge(QObject):
    """Owns the connection to one running LinuxCNC session."""

    positionChanged = Signal(float, float, float)
    # Raw machine coordinates (stat.actual_position, no offsets
    # subtracted) - positionChanged is always work-relative, so this is
    # the separate signal for a readout that wants to show *machine*
    # position (e.g. alongside Work and DTG in the same panel).
    machinePositionChanged = Signal(float, float, float)
    # dtg (distance-to-go), g5x offset, g92 offset, tool length offset -
    # each an (x, y, z) tuple, for a coordinate-systems readout table
    # (work position / DTG / G54 / G92 / TLO rows) alongside positionChanged's
    # already-work-relative X/Y/Z.
    coordinatesChanged = Signal(tuple, tuple, tuple, tuple)
    # Active work coordinate system, as one of WORKSPACES ("G54".."G59.3").
    workspaceChanged = Signal(str)
    homedChanged = Signal(bool, bool, bool)
    # The running HAL's pins and signals for the HAL node page
    # (request_hal_snapshot): {"pins": {name: (type, dir, value, signal)},
    # "signals": {name: value}}, or None when there is no HAL to read.
    halSnapshotRead = Signal(object)
    # A HAL tree command's output and whether halcmd took it.
    halCommandDone = Signal(str, bool)
    # Loading an example into the running HAL (Developer mode, HAL section
    # › Examples): halcmd's output and whether it worked.
    halFileLoaded = Signal(str, bool)
    # The axes homing right now (letters, e.g. ("X", "Y")), on change.
    homingChanged = Signal(tuple)
    # Position/homed state for one "extra" axis (any configured axis
    # beyond X/Y/Z - A, B, C, U, V, or W), kept separate from
    # positionChanged/homedChanged (which stay fixed X/Y/Z signals
    # consumed by the 3D viewport and other XYZ-only widgets) rather than
    # widening those to a variable-length axis count, since the 3D scene
    # has no way to render a rotary/extra axis anyway. Only emitted for
    # axes actually in self.axes (see axesChanged) - a UI iterates
    # self.axes to know which extra axes to build controls for at all,
    # rather than gating a fixed set of per-axis booleans.
    extraPositionChanged = Signal(str, float)
    extraHomedChanged = Signal(str, bool)
    # Emitted once, from launch(), once self.axes is known (read from
    # [TRAJ]COORDINATES in the ini) - lets a UI built and bound before
    # launch() runs (the normal startup order: bind() happens in
    # __init__, launch() happens later in showEvent) still learn the
    # answer instead of having to poll bridge.axes directly. Carries the
    # full configured axis tuple, e.g. ("X","Y","Z") or ("X","Y","Z","A").
    axesChanged = Signal(tuple)
    # The machine's configured travel envelope, read once from the ini's
    # [AXIS_X]/[AXIS_Y]/[AXIS_Z] MIN_LIMIT/MAX_LIMIT (same sections
    # [JOINT_0..2] mirror for this build's trivkins setup) - emitted
    # alongside axesChanged, from the same place in launch(), as a dict
    # {"X": (min, max), "Y": (min, max), "Z": (min, max)} in the
    # machine's native linear units (mm here). Lets the viewport draw a
    # wireframe box showing the real travel limits.
    axisLimitsChanged = Signal(dict)
    # Where each axis sits once homed - [JOINT_n] HOME from the ini,
    # {"X": x, "Y": y, "Z": z} in machine units. Emitted with axisLimitsChanged.
    homePositionChanged = Signal(dict)
    machineOnChanged = Signal(bool)
    estopChanged = Signal(bool)
    unitsChanged = Signal(str)
    motionIdChanged = Signal(int)
    errorReceived = Signal(str)

    # Tool currently in the spindle: (id, diameter, z_offset) - id is -1
    # for "no tool"/T0. diameter/2 and z_offset are shown as the tool's
    # radius/length in a T/F/S readout; LinuxCNC's tool table has no name
    # field, so a UI labels this by id (e.g. "T12") rather than a
    # description string.
    toolChanged = Signal(int, float, float)
    # LinuxCNC's loaded tool table changed on its own (e.g. G10 L1) - the
    # [EMCIO] TOOL_TABLE file has new contents.
    toolTableUpdated = Signal()
    # Commanded feed rate (program units/min, from stat.settings[1]) and
    # the live feed override, as a fraction (1.0 = 100%) - from
    # stat.feedrate, which already reflects feed_override() commands.
    feedChanged = Signal(float, float)
    # Commanded spindle speed (rpm, from stat.settings[2]), the live
    # spindle override fraction (1.0 = 100%), and whether the spindle is
    # actually turning (stat.spindle[0]['enabled']) - direction is
    # carried separately (see spindleDirectionChanged) since it changes
    # far less often and a UI may want to ignore it entirely.
    speedChanged = Signal(float, float, bool)
    # -1 = CCW (M4), 0 = stopped, 1 = CW (M3) - mirrors
    # stat.spindle[0]['direction'] directly.
    spindleDirectionChanged = Signal(int)
    # Actual spindle speed (rpm) and load (%), from HAL feedback pins - each
    # -1 when there's no such feedback (pin missing / not configured).
    spindleFeedbackChanged = Signal(float, float)
    # Coolant: (mist on, flood on) - stat.mist / stat.flood.
    coolantChanged = Signal(bool, bool)
    # Probe input triggered (stat.probe_val), and the tool length sensor's
    # input ([DISPLAY] TLS_PIN, off when not configured).
    probeChanged = Signal(bool)
    tlsChanged = Signal(bool)
    # The 3D probe for the top bar: (wired on this machine, hit). Wired is
    # [DISPLAY] PROBE_INSTALLED, or, when that is AUTO/unset, whether a
    # HAL signal drives PROBE_PIN. Hit is PROBE_PIN's value; PROBE_PIN
    # defaults to motion.probe-input but should name the probe's own
    # signal when the TLS shares that input, so the TLS doesn't light it.
    probeStatusChanged = Signal(bool, bool)
    # The same for the tool length sensor: (wired, hit) from
    # [DISPLAY] TLS_INSTALLED (YES/NO/AUTO) and TLS_PIN (no default).
    tlsStatusChanged = Signal(bool, bool)
    # The M6 routine's (DEBUG, ATC|...) messages (atc.AtcEvent), e.g. a
    # manual change waiting for the operator - never on errorReceived.
    atcEvent = Signal(object)
    # A probing routine's result (probing.ProbeResult), from its
    # (DEBUG, PROBE|...) message - those never reach errorReceived.
    probeResult = Signal(object)
    # The TLS routine's (DEBUG, TLS|...) messages (a measured length or a
    # calibration, see tls.parse_event) - never on errorReceived.
    tlsEvent = Signal(object)
    # The interpreter is idle: no program, MDI command or probing routine
    # running. Emitted on change.
    interpIdleChanged = Signal(bool)
    # motion.digital-out-NN states (stat.dout), as a tuple of bools.
    # Emitted on change.
    digitalOutputsChanged = Signal(tuple)
    # Hard limit and home switch inputs, one (joint name, min, max, home)
    # per joint - from joint.N.neg-lim-sw-in / pos-lim-sw-in / home-sw-in
    # (stat.joint's hard limit flags without the hal module; home is then
    # None). Emitted on change.
    limitSwitchesChanged = Signal(tuple)
    # Max velocity override (stat.max_velocity) and its ceiling ([TRAJ]
    # MAX_LINEAR_VELOCITY), both in machine units per second. Caps every
    # move, rapids included.
    maxVelocityChanged = Signal(float, float)
    # An MDI line the MDI check (set_mdi_check) refused, with the reason.
    mdiRefused = Signal(str)
    # Start from line (run_from_line): the program started at that line
    # after the resume sequence, or the start was dropped (the reason).
    resumeStarted = Signal(int)
    resumeCancelled = Signal(str)

    def __init__(self, ini_path=None, spawn=True, parent=None):
        """spawn=True: launch()  starts its own `linuxcnc <ini>` subprocess
        (the default: `python3 main.py` run standalone). spawn=False: attach
        to an already-running session instead - used when linuxcnc itself
        launched this UI as its DISPLAY program (`linuxcnc lyemna_sim.ini`),
        so a session already exists and starting a second one would just
        hit its "LinuxCNC is still running" lockfile check.
        """
        super().__init__(parent)
        self._ini_path = Path(ini_path) if ini_path else (
            Path(__file__).resolve().parent.parent / "lyemna_sim.ini"
        )
        self._spawn = spawn
        self._proc = None
        self._stat = None
        self._cmd = None
        self._err = None
        self._last_units = None
        # lyemna-ui.error's clear edges: machine turned on, a run started.
        self._error_on = False
        self._was_on = False
        self._was_busy = False
        self._simulated = False
        self._sim_position = [0.0, 0.0, 0.0]
        self._sim_estopped = True
        self._sim_machine_on = False
        self._sim_workspace = WORKSPACES[0]
        self._last_workspace = None
        # One homed flag per axis (X, Y, Z) - mirrors the real bridge's
        # per-joint stat.homed[:3], so homing a single axis via the
        # per-axis Home X/Y/Z buttons only marks that axis homed instead
        # of all three.
        self._sim_homed = [False, False, False]
        self._home_position = {}
        self._spindle_speed_pin = _DEFAULT_SPINDLE_SPEED_PIN
        self._spindle_load_pin = None
        self._sim_workspace_offsets = _sim_offsets_from(0.0, 0.0)
        self._tls_pin = None
        self._probe_pin = DEFAULT_PROBE_PIN
        self._probe_installed = None
        self._tls_status_pin = None
        self._tls_installed = None
        self._tool_table_key = None
        self._last_interp_idle = None
        self._last_dout = None
        self._last_limits = None
        self._last_homing = None
        self._joint_names = ()
        self._sim_dout = [False] * _SIM_DIGITAL_OUTPUTS
        # Simulated position/homed state for each possible "extra" axis
        # (anything beyond X/Y/Z - see AXES) - built for all of them
        # up front rather than only whichever self.axes turns out to
        # list, so jog/home/zero for an extra axis is always safe to call
        # even before launch() has determined self.axes.
        self._sim_extra_position = {axis: 0.0 for axis in AXES if axis not in _XYZ}
        self._sim_extra_homed = {axis: False for axis in AXES if axis not in _XYZ}
        # Simulated T/F/S state - no real interpreter to track these in
        # simulation, so MDI words that would normally change them
        # (T<n>/M6, F<n>, S<n>, M3/M4/M5) are parsed directly out of the
        # MDI line text (see _simulate_mdi) and stored here instead.
        self._sim_tool_id = -1
        self._sim_tool_diameter = 0.0
        self._sim_tool_zoffset = 0.0
        # The G30 position (machine X/Y/Z), 0 until set, like LinuxCNC's
        # parameters 5181-5183 on a new parameter file.
        self._sim_g30 = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        # G91 in effect for simulated MDI moves (_simulate_move).
        self._sim_incremental = False
        # Start from line waiting for its resume sequence to finish (see
        # run_from_line): {"line", "serial", "idle_polls", "copy"}, or None.
        self._pending_resume = None
        # The program the UI loaded (load_program); while LinuxCNC has the
        # start-from-line copy open instead (resume.skip_safe_lines), its
        # path - the original is opened again once that run ends.
        self._program_path = None
        self._resume_copy = None
        self._resume_copy_ran = False
        self._resume_dir = None   # private temp folder for that copy
        self._sim_feed = 0.0
        self._sim_feed_override = 1.0
        self._sim_speed = 0.0
        self._sim_speed_override = 1.0
        self._sim_spindle_direction = 0
        self._sim_mist = False
        self._sim_flood = False
        self._max_velocity_limit = 0.0
        self._sim_max_velocity = 0.0
        # Continuous jog state for simulated mode: {axis_letter: velocity}
        # for each axis currently being held-jogged, advanced once per
        # poll tick in _emit_sim_position (the poll timer already runs at
        # _POLL_INTERVAL_MS, so it doubles as the simulated interpolator
        # instead of needing a second timer). jog_stop()/an empty dict
        # means "not jogging".
        self._sim_jogging = {}
        # The machine's actually-configured axis letters, in order (e.g.
        # ("X","Y","Z") or ("X","Y","Z","A")) - read once from
        # [TRAJ]COORDINATES in the ini at launch (see
        # _read_ini_coordinates). Jog/home/zero for an axis not in here
        # are gated on this everywhere a UI offers them, so calling one
        # for an unconfigured axis is a harmless no-op rather than
        # erroring against a nonexistent joint.
        self.axes = _XYZ
        # Which joints drive each axis - read at launch (see
        # _axis_joints_from). stat.homed and cmd.home() count in joints,
        # not axes: on the XYYZ gantry Z is joint 3, and joint 2 is Y's
        # second motor.
        self._axis_joints = {}

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(_POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll)

    @property
    def ini_path(self):
        return self._ini_path

    @property
    def is_simulated(self):
        """True once launch() has fallen back to the in-process simulation
        (see module docstring) - i.e. there's no real linuxcnc session
        actually executing motion, so callers like the viewport's Play
        button should drive their own local preview animation instead of
        expecting run_program()/positionChanged to move anything."""
        return self._simulated

    def launch(self):
        """Connect to LinuxCNC. Spawns `linuxcnc <ini>` first unless this
        bridge was built with spawn=False. Falls back to an in-process
        simulation (see module docstring) when the `linuxcnc` module isn't
        installed, rather than raising."""
        self._emit_ini_units()
        coordinates = self._read_ini_coordinates()
        self.axes = tuple(axis for axis in AXES if axis in coordinates)
        self._axis_joints = _axis_joints_from(self.read_ini_value("KINS", "KINEMATICS"))
        try:
            joint_count = int(self.read_ini_value("KINS", "JOINTS") or len(self.axes))
        except ValueError:
            joint_count = len(self.axes)
        self._joint_names = _joint_names(self._axis_joints, max(0, min(joint_count, 16)))
        self.axesChanged.emit(self.axes)
        limits = self._read_ini_axis_limits()
        self.axisLimitsChanged.emit(limits)
        if "X" in limits and "Y" in limits:
            self._sim_workspace_offsets = _sim_offsets_from(
                min(limits["X"]), min(limits["Y"])
            )
        self._sim_workspace_offsets.update(self._read_dev_workspaces())
        self._spindle_speed_pin = (
            self.read_ini_value("DISPLAY", "SPINDLE_SPEED_PIN") or _DEFAULT_SPINDLE_SPEED_PIN
        )
        self._spindle_load_pin = self.read_ini_value("DISPLAY", "SPINDLE_LOAD_PIN")
        self._tls_pin = self.read_ini_value("DISPLAY", "TLS_PIN")
        raw_tls_pin = self._tls_pin
        self._tls_status_pin = parse_tls_pin(raw_tls_pin)
        self._tls_installed = parse_probe_installed(
            self.read_ini_value("DISPLAY", "TLS_INSTALLED")
        )
        if raw_tls_pin and self._tls_status_pin is None:
            log.warning("[DISPLAY] TLS_PIN is not a valid HAL pin name; no TLS shown")
        self._probe_pin = parse_probe_pin(self.read_ini_value("DISPLAY", "PROBE_PIN"))
        self._probe_installed = parse_probe_installed(
            self.read_ini_value("DISPLAY", "PROBE_INSTALLED")
        )
        if self._probe_pin is None:
            # A malformed pin name is treated as no probe rather than
            # guessed at; say so once instead of failing silently.
            log.warning(
                "[DISPLAY] PROBE_PIN is not a valid HAL pin name; no probe shown"
            )
        try:
            self._max_velocity_limit = float(
                self.read_ini_value("TRAJ", "MAX_LINEAR_VELOCITY") or 0.0
            )
        except ValueError:
            self._max_velocity_limit = 0.0
        self._sim_max_velocity = self._max_velocity_limit
        self._home_position = self._read_ini_home_position()
        self.homePositionChanged.emit(self._home_position)

        if linuxcnc is None:
            self._launch_simulated()
            return

        if self._spawn:
            if not self._ini_path.exists():
                raise RuntimeError(f"LinuxCNC config not found: {self._ini_path}")
            self._proc = subprocess.Popen(
                ["linuxcnc", str(self._ini_path)],
                cwd=str(self._ini_path.parent),
                stdin=subprocess.PIPE,
            )

        # The linuxcnc Python bindings on this build have a bug: calling
        # stat.poll() before the NML channel exists raises a real
        # linuxcnc.error *once*, and then every poll() call on *any* stat
        # object for the rest of the process's life raises a bare
        # SystemError ("error return without exception set") instead -
        # i.e. the first premature poll wedges the interpreter, not just
        # one object. Giving the NML channel time to come up before the
        # very first poll avoids ever triggering that path. When attaching
        # to a session linuxcnc itself already started (spawn=False), task/
        # motion/io are already up by the time our DISPLAY program runs, so
        # a short grace is enough insurance rather than the full startup one.
        time.sleep(_STARTUP_GRACE_S if self._spawn else _ATTACH_GRACE_S)

        try:
            self._wait_for_startup()
        except Exception:
            self.shutdown()
            raise

        self._poll_timer.start()

    def _launch_simulated(self):
        log.warning(
            "the 'linuxcnc' Python module is not available on this machine; "
            "running an in-process position/jog simulation instead of "
            "connecting to a real LinuxCNC session."
        )
        self._simulated = True
        self._sim_position = [0.0, 0.0, 0.0]
        self._poll_timer.start()
        self._emit_sim_position()

    def _emit_sim_position(self):
        self.positionChanged.emit(*self._sim_position)
        # No HAL here: only PROBE_INSTALLED / TLS_INSTALLED = YES show a
        # (never hit) probe / TLS.
        self._emit_probe_status()
        self._emit_tls_status()
        # No real interpreter state to derive DTG/G92/TLO from in
        # simulation - they report zero rather than being omitted, so the
        # coordinate table still has a well-defined row to show. g5x_offset
        # is the one exception: it's driven by the selected workspace (see
        # _sim_workspace_offsets) so the 3D grid still visibly moves when
        # switching G54/G55/G56/... in simulation, same as it would from a
        # real machine's actual offset table.
        zero = (0.0, 0.0, 0.0)
        g5x = self._sim_workspace_offsets[self._sim_workspace]
        self.coordinatesChanged.emit(zero, g5x, zero, zero)
        # machine = work + g5x (the same relationship _work_position()
        # inverts for the real bridge: work = machine - g5x - g92 - tool,
        # with g92/tool at zero here), so the simulated machine-position
        # readout still moves in step with the selected workspace.
        self.machinePositionChanged.emit(*(self._sim_position[i] + g5x[i] for i in range(3)))
        self.workspaceChanged.emit(self._sim_workspace)
        self.estopChanged.emit(self._sim_estopped)
        self.machineOnChanged.emit(self._sim_machine_on)
        self.homedChanged.emit(*self._sim_homed)
        for axis in self.axes:
            if axis in _XYZ:
                continue
            self.extraPositionChanged.emit(axis, self._sim_extra_position[axis])
            self.extraHomedChanged.emit(axis, self._sim_extra_homed[axis])
        self.toolChanged.emit(self._sim_tool_id, self._sim_tool_diameter, self._sim_tool_zoffset)
        self.feedChanged.emit(self._sim_feed, self._sim_feed_override)
        spindle_on = self._sim_spindle_direction != 0
        self.speedChanged.emit(self._sim_speed, self._sim_speed_override, spindle_on)
        self.spindleDirectionChanged.emit(self._sim_spindle_direction)
        # No real drive to report load in simulation, so load stays unknown.
        actual = self._sim_speed * self._sim_speed_override if spindle_on else 0.0
        self.spindleFeedbackChanged.emit(actual, -1.0)
        self.coolantChanged.emit(self._sim_mist, self._sim_flood)
        self.maxVelocityChanged.emit(self._sim_max_velocity, self._max_velocity_limit)
        self._set_dout(tuple(self._sim_dout))
        # No switches in simulation: all clear.
        self._set_limits(tuple((name, False, False, False) for name in self._joint_names))
        # No interpreter in simulation: always idle.
        self._set_interp_idle(True)

    def _set_dout(self, states):
        if states != self._last_dout:
            self._last_dout = states
            self.digitalOutputsChanged.emit(states)

    def _set_limits(self, switches):
        if switches != self._last_limits:
            self._last_limits = switches
            self.limitSwitchesChanged.emit(switches)

    def _limit_switches(self):
        rows = []
        for joint, name in enumerate(self._joint_names):
            stat_joint = self._stat.joint[joint] if joint < len(self._stat.joint) else {}
            states = []
            for pin, flag in (("neg-lim-sw-in", "min_hard_limit"),
                              ("pos-lim-sw-in", "max_hard_limit"),
                              ("home-sw-in", None)):
                value = self._read_hal_pin(f"joint.{joint}.{pin}")
                if value is None and flag is not None:
                    value = stat_joint.get(flag)
                states.append(None if value is None else bool(value))
            rows.append((name, *states))
        return tuple(rows)

    def _set_interp_idle(self, idle):
        if idle != self._last_interp_idle:
            self._last_interp_idle = idle
            if self._resume_copy is not None:
                # The start-from-line copy ran and stopped (end, Stop or
                # error): the next Play runs the real program again.
                if not idle:
                    self._resume_copy_ran = True
                elif self._resume_copy_ran:
                    self._run(self._reopen_original)
            self.interpIdleChanged.emit(idle)

    @property
    def interp_idle(self):
        return bool(self._last_interp_idle)

    def _set_homing(self, axes):
        if axes != self._last_homing:
            self._last_homing = axes
            self.homingChanged.emit(axes)

    def replay_state(self):
        """Send the current state again to a UI that was just rebuilt (a new
        interface theme): the values sent once at launch, and the ones
        otherwise sent only when they change. The rest is sent every poll."""
        self.axesChanged.emit(self.axes)
        self.axisLimitsChanged.emit(self._read_ini_axis_limits())
        self.homePositionChanged.emit(self._home_position)
        units = self._last_units
        self._last_units = None
        self._last_workspace = None
        self._last_interp_idle = None
        self._last_dout = None
        self._last_limits = None
        homing = self._last_homing
        self._last_homing = None
        self._set_homing(homing or ())
        if units is not None:
            self._last_units = units
            self.unitsChanged.emit(units)

    def subroutine_dir(self):
        """First [RS274NGC] SUBROUTINE_PATH folder, resolved against the
        ini's directory; None when unset."""
        value = self.read_ini_value("RS274NGC", "SUBROUTINE_PATH")
        if not value:
            return None
        first = value.split(":", 1)[0].strip()
        return self._ini_path.parent / first if first else None

    def _emit_ini_units(self):
        # Native machine unit from [TRAJ]LINEAR_UNITS in the ini, read once
        # at launch so the UI shows the real configured unit immediately
        # instead of a hardcoded default. Parsed as plain text (not via
        # linuxcnc.ini()) so this works even when the linuxcnc module isn't
        # installed, e.g. developing the UI on a non-LinuxCNC machine.
        # _poll() takes over once connected and emits again whenever
        # program_units (G20/G21) changes it live.
        units = self._read_ini_linear_units()
        self._last_units = units
        self.unitsChanged.emit(units)

    def machine_linear_units(self):
        """The machine's own unit, [TRAJ]LINEAR_UNITS ("mm", "in" or
        "cm"): unlike unitsChanged it doesn't follow a program's G20/G21,
        so it suits labels that describe the machine (vise sizes)."""
        if getattr(self, "_machine_units", None) is None:
            self._machine_units = self._read_ini_linear_units()
        return self._machine_units

    def _read_ini_linear_units(self):
        try:
            text = self._ini_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return "mm"

        section = None
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().upper()
                continue
            if section != "TRAJ" or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key.strip().upper() != "LINEAR_UNITS":
                continue
            value = value.strip().lower()
            if value in ("inch", "in", "imperial"):
                return "in"
            if value in ("mm", "metric"):
                return "mm"
            if value in ("cm",):
                return "cm"
            return value or "mm"
        return "mm"

    def workspace_offsets(self):
        """{"G54": (x, y, z), ..., "G59.3": (...)} - every work coordinate
        system's stored offset, in machine units. Lets a viewer place a
        program's points that run in a workspace other than the active one
        (stat only reports the active workspace's offset, g5x_offset).

        Read from the interpreter's parameter file ([RS274NGC]
        PARAMETER_FILE, params 5221..5223 for G54, +20 per workspace),
        which LinuxCNC rewrites as offsets change - the active workspace's
        own entry may briefly lag a touch-off, so callers should prefer
        the live g5x_offset for that one. Simulated mode has no parameter
        file and reports its synthetic offsets instead."""
        if self._simulated:
            return dict(self._sim_workspace_offsets)

        params = {}
        var_path = self._read_ini_parameter_file()
        try:
            text = var_path.read_text(encoding="utf-8", errors="ignore") if var_path else ""
        except OSError:
            text = ""
        for raw_line in text.splitlines():
            fields = raw_line.split()
            if len(fields) < 2:
                continue
            try:
                params[int(fields[0])] = float(fields[1])
            except ValueError:
                continue

        offsets = {}
        for i, name in enumerate(WORKSPACES):
            base = 5221 + 20 * i
            offsets[name] = tuple(params.get(base + axis, 0.0) for axis in range(3))
        return offsets

    def _read_dev_workspaces(self):
        """Simulation-only work offsets for development/testing, from
        _DEV_WORKSPACES_FILE next to the ini: `G54 = x, y, z` lines under
        [WORKSPACES]. A missing file means no overrides."""
        path = self._ini_path.parent / _DEV_WORKSPACES_FILE
        if not path.exists():
            return {}
        parser = configparser.ConfigParser(inline_comment_prefixes=("#", ";"))
        parser.optionxform = str.upper
        try:
            parser.read(path, encoding="utf-8")
        except configparser.Error as exc:
            self.errorReceived.emit(f"{path.name}: {exc}")
            return {}
        offsets = {}
        if not parser.has_section("WORKSPACES"):
            return offsets
        for name, value in parser.items("WORKSPACES"):
            try:
                x, y, z = (float(v) for v in value.split(","))
            except ValueError:
                self.errorReceived.emit(
                    f"{path.name}: {name} = {value!r} - expected 'x, y, z'"
                )
                continue
            if name not in WORKSPACES:
                self.errorReceived.emit(f"{path.name}: unknown workspace {name}")
                continue
            offsets[name] = (x, y, z)
        return offsets

    def read_ini_value(self, wanted_section, wanted_key):
        """First `KEY = value` in `[SECTION]`, stripped; None when absent."""
        values = self.read_ini_values(wanted_section, wanted_key)
        return values[0] if values else None

    def read_ini_values(self, wanted_section, wanted_key):
        """Every `KEY = value` in `[SECTION]` (a key such as REMAP can
        repeat), stripped, in file order; [] when absent or unreadable."""
        try:
            text = self._ini_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return []

        values = []
        section = None
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().upper()
                continue
            if section != wanted_section or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key.strip().upper() == wanted_key and value.strip():
                values.append(value.strip())
        return values

    def remapped_codes(self):
        """The codes the ini remaps ([RS274NGC] REMAP), e.g. {"M6", "M26"}:
        what must not run while LinuxCNC skips to a start line
        (resume.skip_safe_lines). Raises resume.ResumeError on a REMAP line
        it can't read."""
        return remapped_codes(self.read_ini_values("RS274NGC", "REMAP"))

    def _read_ini_parameter_file(self):
        # [RS274NGC]PARAMETER_FILE, resolved against the ini's own
        # directory the same way LinuxCNC resolves it. None when unset.
        try:
            text = self._ini_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return None

        section = None
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().upper()
                continue
            if section != "RS274NGC" or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key.strip().upper() != "PARAMETER_FILE" or not value.strip():
                continue
            return self._ini_path.parent / value.strip()
        return None

    def _read_ini_coordinates(self):
        # [TRAJ]COORDINATES lists the configured axis letters (e.g.
        # "XYZ" or "XYZA") - standard LinuxCNC ini format, same section
        # _read_ini_linear_units reads. Parsed as plain text for the same
        # reason: works even when the linuxcnc module isn't installed.
        try:
            text = self._ini_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return "XYZ"

        section = None
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().upper()
                continue
            if section != "TRAJ" or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key.strip().upper() != "COORDINATES":
                continue
            return value.strip().upper()
        return "XYZ"

    def _read_ini_axis_limits(self):
        # [AXIS_X]/[AXIS_Y]/[AXIS_Z]'s own MIN_LIMIT/MAX_LIMIT - the
        # machine's real soft-limit travel envelope in each direction,
        # same sections [JOINT_0..2] mirror for this build's trivkins
        # setup (one joint per linear axis, no shared kinematics to
        # diverge from the AXIS_* values). Parsed as plain text for the
        # same reason _read_ini_coordinates is: works even when the
        # linuxcnc module isn't installed. Returns {} for any axis whose
        # section is missing or malformed, rather than raising - a UI
        # should treat a missing axis as "no known limit" instead of
        # failing to start.
        try:
            text = self._ini_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return {}

        limits = {}
        section = None
        pending_min = {}
        pending_max = {}
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().upper()
                continue
            if "=" not in line:
                continue
            axis = {"AXIS_X": "X", "AXIS_Y": "Y", "AXIS_Z": "Z"}.get(section)
            if axis is None:
                continue
            key, _, value = line.partition("=")
            key = key.strip().upper()
            try:
                value = float(value.strip())
            except ValueError:
                continue
            if key == "MIN_LIMIT":
                pending_min[axis] = value
            elif key == "MAX_LIMIT":
                pending_max[axis] = value

        for axis in ("X", "Y", "Z"):
            if axis in pending_min and axis in pending_max:
                limits[axis] = (pending_min[axis], pending_max[axis])
        return limits

    def _read_ini_home_position(self):
        # Each [JOINT_n]'s AXIS letter and HOME value. LinuxCNC defaults
        # HOME to 0 when a joint doesn't set it, so a missing value is 0.0.
        try:
            text = self._ini_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return {}

        joints = {}
        section = None
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().upper()
                continue
            if section is None or not section.startswith("JOINT_") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            joint = joints.setdefault(section, {})
            joint[key.strip().upper()] = value.strip()

        home = {}
        for joint in joints.values():
            axis = joint.get("AXIS", "").upper()
            if axis not in ("X", "Y", "Z"):
                continue
            try:
                home[axis] = float(joint.get("HOME", 0.0))
            except ValueError:
                home[axis] = 0.0
        return home

    def machine_position(self):
        """Current machine position (x, y, z), or None if not connected
        to a real session."""
        if self._simulated or self._stat is None:
            return None
        try:
            self._stat.poll()
        except _TRANSIENT_ERRORS:
            return None
        return tuple(self._stat.actual_position[:3])

    def shutdown(self):
        self._poll_timer.stop()
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=5)
        self._proc = None
        if self._resume_dir is not None:
            shutil.rmtree(self._resume_dir, ignore_errors=True)
            self._resume_dir = None

    def _wait_for_startup(self):
        deadline = time.time() + _STARTUP_TIMEOUT
        while time.time() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise RuntimeError(
                    f"linuxcnc exited early (code {self._proc.returncode}) "
                    f"while starting up with {self._ini_path}"
                )
            try:
                if self._stat is None:
                    self._stat = linuxcnc.stat()
                    self._cmd = linuxcnc.command()
                    self._err = linuxcnc.error_channel()
                self._stat.poll()
                # Any real task state means task is up - not only ESTOP: the
                # sim starts there (its E-stop chain is a loopback), but on
                # the machine the EtherCAT E-stop input is already closed,
                # so LinuxCNC comes up in ESTOP_RESET.
                if (
                    self._stat.axis_mask != 0
                    and self._stat.cycle_time != 0.0
                    and self._stat.linear_units != 0.0
                    and self._stat.task_state in _TASK_STATES
                ):
                    return
            except _TRANSIENT_ERRORS:
                pass
            time.sleep(0.1)
        raise RuntimeError("timed out waiting for LinuxCNC to start")

    def _work_position(self):
        # stat.actual_position is always raw machine coordinates - a DRO
        # is supposed to show *work* coordinates, so the active G5x/G92
        # offsets (and tool length offset) must be subtracted here, same
        # as real LinuxCNC GUIs do (see e.g. hal_glib.py's update()).
        # Without this, a G10 L20 touch-off - including the existing
        # Zero X/Y/Z buttons - changes the offset but the displayed
        # position never visibly moves.
        p = self._stat.actual_position
        g5x = self._stat.g5x_offset
        g92 = self._stat.g92_offset
        tool = self._stat.tool_offset
        return tuple(p[i] - g5x[i] - g92[i] - tool[i] for i in range(3))

    def _coordinate_rows(self):
        # dtg: LinuxCNC's own running distance-to-go for the current
        # motion, already work-relative - no offset subtraction needed.
        dtg = tuple(self._stat.dtg[:3])
        g5x = tuple(self._stat.g5x_offset[:3])
        g92 = tuple(self._stat.g92_offset[:3])
        tool = tuple(self._stat.tool_offset[:3])
        return dtg, g5x, g92, tool

    def _emit_tfs(self):
        # Tool: stat.tool_in_spindle is the id of whatever's loaded (-1 =
        # none); stat.tool_table is a list of (id, x, y, z, a, b, c, u, v,
        # w, diameter, frontangle, backangle, orientation) tuples (see
        # third_party/rs274/interpret.py's empty_spindle_data for this
        # shape) - z (index 3) is the tool length offset, diameter (index
        # 10) the tool radius doubled. No name field exists in the NML
        # tool table, so a UI labels this by id alone (e.g. "T12").
        tool_id = self._stat.tool_in_spindle
        diameter = 0.0
        zoffset = 0.0
        for entry in self._stat.tool_table:
            if entry[0] == tool_id:
                zoffset = entry[3]
                diameter = entry[10]
                break
        self.toolChanged.emit(tool_id, diameter, zoffset)

        # LinuxCNC rewrites the table file itself on e.g. a G10 L1 touch-off
        # - tell the UI to re-read it when the loaded table changes.
        table_key = tuple((e[0], e[3], e[10]) for e in self._stat.tool_table if e[0] > 0)
        if self._tool_table_key is not None and table_key != self._tool_table_key:
            self.toolTableUpdated.emit()
        self._tool_table_key = table_key

        # settings[1]/settings[2] are the last-commanded F/S words (not
        # the override-adjusted actual rate) - stat.feedrate/spindlerate
        # (or per-spindle stat.spindle[0]['override'] on a multi-spindle
        # build) are the live override fractions (1.0 = 100%) already
        # applied on top of those.
        feed = self._stat.settings[1]
        feed_override = self._stat.feedrate
        self.feedChanged.emit(feed, feed_override)

        spindle = self._stat.spindle[0] if getattr(self._stat, "spindle", None) else None
        if spindle is not None:
            speed_override = spindle.get("override", 1.0)
            spindle_on = bool(spindle.get("enabled", False))
            direction = spindle.get("direction", 0)
            motion_speed = spindle.get("speed", 0.0)
        else:
            # Older linuxcnc Python bindings expose these as flat
            # stat.spindle_* scalars instead of a per-spindle dict list.
            speed_override = getattr(self._stat, "spindlerate", 1.0)
            spindle_on = bool(getattr(self._stat, "spindle_enabled", False))
            direction = getattr(self._stat, "spindle_direction", 0)
            motion_speed = getattr(self._stat, "spindle_speed", 0.0)
        speed = commanded_spindle_speed(motion_speed, self._stat.settings[2], spindle_on)
        self.speedChanged.emit(speed, speed_override, spindle_on)
        self.spindleDirectionChanged.emit(direction)
        self.coolantChanged.emit(bool(self._stat.mist), bool(self._stat.flood))
        self.probeChanged.emit(bool(self._stat.probe_val))
        self.tlsChanged.emit(bool(self._read_hal_pin(self._tls_pin)))
        self._emit_probe_status()
        self._emit_tls_status()
        max_velocity = self._stat.max_velocity
        # Without an ini ceiling, the first reported value (LinuxCNC starts
        # at the configured max) serves as the slider's 100%.
        if self._max_velocity_limit <= 0:
            self._max_velocity_limit = max_velocity
        self.maxVelocityChanged.emit(max_velocity, self._max_velocity_limit)

        actual = actual_spindle_rpm(
            self._read_hal_pin(self._spindle_speed_pin),
            self._pin_has_writer(self._spindle_speed_pin),
            self._read_hal_pin(_SPINDLE_SPEED_OUT_PIN),
            spindle_on,
        )
        load = self._read_hal_pin(self._spindle_load_pin)
        self.spindleFeedbackChanged.emit(
            actual,
            max(0.0, load) if load is not None else -1.0,
        )

    def _device_status(self, pin, forced):
        """(wired, hit) for a probe-like input: wired is forced (YES/NO) or,
        when None, whether a HAL signal drives the pin; hit is its value."""
        installed = forced if forced is not None else self._pin_has_writer(pin)
        hit = installed and bool(self._read_hal_pin(pin))
        return installed, hit

    def _emit_probe_status(self):
        self.probeStatusChanged.emit(*self._device_status(self._probe_pin, self._probe_installed))

    def _emit_tls_status(self):
        self.tlsStatusChanged.emit(*self._device_status(self._tls_status_pin, self._tls_installed))

    # -- HAL snapshot (HAL node page) ------------------------------------

    _HAL_SNAPSHOT_LIMIT = 4 * 1024 * 1024    # bytes of halcmd output read
    _HAL_SNAPSHOT_TIMEOUT_MS = 3000
    # A file with a loadusr -W (a board, a component) waits for it to start.
    _HAL_LOAD_TIMEOUT_MS = 20000

    def request_hal_snapshot(self, full=False):
        """Read the running HAL's pins and signals (halcmd -s show pin /
        sig, in the background), with `full` its parameters, components,
        functions and threads too (the HAL tree); halSnapshotRead gets
        them, or None with no LinuxCNC (the simulated mode, Windows). One
        read at a time."""
        from PySide6.QtCore import QProcess  # noqa: PLC0415

        halcmd = shutil.which("halcmd")
        if self._simulated or halcmd is None:
            QTimer.singleShot(0, lambda: self.halSnapshotRead.emit(None))
            return
        if getattr(self, "_hal_snapshot_busy", False):
            return
        self._hal_snapshot_busy = True
        outputs = {}
        # Pins, parameters and signals in script mode (one line each, the
        # owner first); components, functions and threads in the plain
        # format, whose columns are steadier across versions.
        queue = [("pin", ["-s", "show", "pin"]), ("sig", ["-s", "show", "sig"])]
        if full:
            queue += [("param", ["-s", "show", "param"]), ("comp", ["show", "comp"]),
                      ("funct", ["show", "funct"]), ("thread", ["show", "thread"])]

        def run(what, args):
            proc = QProcess(self)
            proc.setProgram(halcmd)
            proc.setArguments(args)
            timer = QTimer(proc)
            timer.setSingleShot(True)
            timer.timeout.connect(proc.kill)
            proc.finished.connect(lambda *_: done(proc, what))
            proc.start()
            timer.start(self._HAL_SNAPSHOT_TIMEOUT_MS)

        def done(proc, what):
            data = bytes(proc.readAllStandardOutput().data()[:self._HAL_SNAPSHOT_LIMIT])
            ok = proc.exitStatus() == QProcess.NormalExit and proc.exitCode() == 0
            proc.deleteLater()
            outputs[what] = data.decode("utf-8", errors="replace") if ok else None
            if queue:
                run(*queue.pop(0))
                return
            self._hal_snapshot_busy = False
            if outputs.get("pin") is None:
                self.halSnapshotRead.emit(None)
                return
            snapshot = parse_hal_snapshot(outputs["pin"], outputs.get("sig") or "")
            if full:
                snapshot.update(parse_hal_extras(outputs.get("param") or "", outputs.get("comp") or "",
                                                 outputs.get("funct") or "", outputs.get("thread") or ""))
            snapshot["full"] = full
            self.halSnapshotRead.emit(snapshot)

        run(*queue.pop(0))

    def run_hal_command(self, text):
        """Run a HAL tree command line on the running HAL (halcmd, no
        shell; hal_graph.check_hal_command says which). halCommandDone gets
        its output. Raises HalEditError for a refused command."""
        from PySide6.QtCore import QProcess  # noqa: PLC0415

        from .hal_graph import HalEditError, check_hal_command  # noqa: PLC0415

        words, _writes = check_hal_command(text)
        halcmd = shutil.which("halcmd")
        if self._simulated or halcmd is None:
            raise HalEditError("No running HAL here (simulation without LinuxCNC).")
        proc = QProcess(self)
        proc.setProgram(halcmd)
        proc.setArguments(words)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)

        def done(*_args):
            data = bytes(proc.readAll().data()[:self._HAL_SNAPSHOT_LIMIT]).decode("utf-8", errors="replace")
            ok = proc.exitStatus() == QProcess.NormalExit and proc.exitCode() == 0
            proc.deleteLater()
            self.halCommandDone.emit(data.strip() or ("OK" if ok else "Failed"), ok)

        proc.finished.connect(done)
        proc.start()
        timer.start(self._HAL_SNAPSHOT_TIMEOUT_MS)

    def hal_component_exists(self, name):
        """True when the running HAL has a component `name` (a loaded
        realtime module such as and2, or a userspace one). False without
        a running HAL."""
        if self._simulated or hal is None:
            return False
        from . import ui_hal  # noqa: PLC0415 - hal needs a component in this process first
        if ui_hal.component() is None:
            return False
        try:
            return bool(hal.component_exists(name))
        except (RuntimeError, TypeError, ValueError, AttributeError):
            return False

    def load_hal_file(self, path):
        """Add an example's HAL file to the running HAL: halcmd -i <ini>
        -f <file>, no shell, as the postgui files are run. Only the
        example folders' own files (hal_examples.is_example_file), so
        nothing else reaches the running HAL this way. halFileLoaded gets
        halcmd's output. Raises HalEditError when refused."""
        from PySide6.QtCore import QProcess  # noqa: PLC0415

        from .hal_examples import is_example_file  # noqa: PLC0415
        from .hal_graph import HalEditError  # noqa: PLC0415

        halcmd = shutil.which("halcmd")
        if self._simulated or halcmd is None:
            raise HalEditError("No running HAL here (simulation without LinuxCNC).")
        if not is_example_file(path):
            raise HalEditError("Only the HAL examples (examples/hal/<name>/<name>.hal) load here.")
        proc = QProcess(self)
        proc.setProgram(halcmd)
        proc.setArguments(["-i", str(self.ini_path), "-f", str(Path(path).resolve())])
        proc.setWorkingDirectory(str(Path(self.ini_path).parent))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)

        def done(*_args):
            data = bytes(proc.readAll().data()[:self._HAL_SNAPSHOT_LIMIT]).decode("utf-8", errors="replace")
            ok = proc.exitStatus() == QProcess.NormalExit and proc.exitCode() == 0
            proc.deleteLater()
            self.halFileLoaded.emit(data.strip() or ("Loaded." if ok else "halcmd failed."), ok)

        proc.finished.connect(done)
        proc.start()
        timer.start(self._HAL_LOAD_TIMEOUT_MS)

    @staticmethod
    def _pin_has_writer(name):
        """True when a HAL signal with a writer is netted to the pin: the
        input is wired to something. An unconnected motion.probe-input (the
        sim, a machine with no probe) reads False."""
        if hal is None or not name:
            return False
        try:
            return bool(hal.pin_has_writer(name))
        except (RuntimeError, NameError, TypeError, ValueError, AttributeError):
            return False

    def read_hal_signals(self):
        """{signal: value text} for every signal of the running HAL, read in
        one call from HAL's shared memory (hal.get_info_signals: ~0.25 ms
        for 300 signals on the Pi, no halcmd process), so the HAL page can
        follow values 10 times a second (a jog). Read-only. None without a
        running HAL (simulated mode, Windows) or when HAL refuses: the page
        then keeps the once-a-second snapshot."""
        if self._simulated or hal is None:
            return None
        from . import ui_hal  # noqa: PLC0415 - hal needs a component in this process first
        if ui_hal.component() is None:
            return None
        try:
            info = hal.get_info_signals()
        except (RuntimeError, AttributeError, TypeError, ValueError):
            return None
        out = {}
        for entry in info[:_HAL_SIGNALS_LIMIT]:
            name = entry.get("NAME") if isinstance(entry, dict) else None
            if isinstance(name, str) and 0 < len(name) <= 120:
                out[name] = format_hal_value(entry.get("TYPE"), entry.get("VALUE"))
        return out

    @staticmethod
    def _read_hal_pin(name):
        if hal is None or not name:
            return None
        try:
            return float(hal.get_value(name))
        except (RuntimeError, NameError, TypeError, ValueError):
            return None

    def _poll(self):
        if self._simulated:
            # Advances any axis currently being held-jogged (jog_start/
            # jog_stop) by one tick's worth of motion - done here, not in
            # _emit_sim_position itself, since that's also called from
            # several one-shot actions (home, mdi, ...) that must not
            # silently add extra jog motion each time they run.
            self._advance_sim_jog()
            self._emit_sim_position()
            return

        try:
            self._stat.poll()
        except _TRANSIENT_ERRORS as exc:
            self.errorReceived.emit(str(exc))
            return

        # coordinatesChanged first: a listener using both (e.g. the
        # viewport converting positionChanged's work-relative value back
        # to absolute machine coordinates) should see this tick's offset,
        # not whatever was cached from the previous poll.
        self.coordinatesChanged.emit(*self._coordinate_rows())
        x, y, z = self._work_position()
        self.positionChanged.emit(x, y, z)
        self.machinePositionChanged.emit(*self._stat.actual_position[:3])

        workspace = WORKSPACES[max(0, min(self._stat.g5x_index - 1, len(WORKSPACES) - 1))]
        if workspace != self._last_workspace:
            self._last_workspace = workspace
            self.workspaceChanged.emit(workspace)

        self.homedChanged.emit(*(self._axis_homed(axis) for axis in _XYZ))
        self._set_homing(tuple(
            axis for axis in self.axes
            if any(self._stat.joint[j].get("homing") for j in self._joints_for(axis))
        ))
        # stat.actual_position is always a 9-element XYZABCUVW array
        # regardless of how many axes are actually configured, so
        # indexing by AXES.index(axis) is always valid to read even for
        # an axis not in self.axes - the UI is expected to gate on
        # self.axes rather than only on these signals firing.
        for axis in self.axes:
            if axis in _XYZ:
                continue
            index = AXES.index(axis)
            self.extraPositionChanged.emit(axis, self._stat.actual_position[index])
            self.extraHomedChanged.emit(axis, self._axis_homed(axis))
        self.machineOnChanged.emit(self._stat.task_state == linuxcnc.STATE_ON)
        self.estopChanged.emit(self._stat.task_state == linuxcnc.STATE_ESTOP)
        self._clear_error_pin()
        self._set_interp_idle(self._stat.interp_state == linuxcnc.INTERP_IDLE)
        self._poll_resume()
        self._emit_tfs()
        self._set_dout(tuple(bool(v) for v in self._stat.dout))
        self._set_limits(self._limit_switches())
        # motion_id is a unique sequential id per individually queued
        # motion (one per G0/G1, one per tessellated arc sub-segment) -
        # the same thing AXIS/gremlin track for real-time backplot
        # progress. motion_line only identifies the *source line*, which
        # is coarser (many motions can share one line, e.g. one arc);
        # position alone can't say *which* motion put the tool there.
        self.motionIdChanged.emit(self._stat.motion_id)

        units = _UNITS_BY_CANON.get(self._stat.program_units, "mm")
        if units != self._last_units:
            self._last_units = units
            self.unitsChanged.emit(units)

        try:
            error = self._err.poll()
        except _TRANSIENT_ERRORS as exc:
            self.errorReceived.emit(str(exc))
            return
        if error:
            _kind, text = error
            if is_atc_event(text):
                event = parse_atc_event(text)
                if event is not None:
                    self.atcEvent.emit(event)
                else:
                    self.errorReceived.emit(f"Unreadable tool change message: {text[:200]}")
                return
            if is_tls_event(text):
                event = parse_tls_event(text)
                if event is not None:
                    self.tlsEvent.emit(event)
                else:
                    self.errorReceived.emit(f"Unreadable tool length sensor message: {text[:200]}")
                return
            if is_probe_result(text):
                result = parse_probe_result(text)
                if result is not None:
                    self.probeResult.emit(result)
                else:
                    self.errorReceived.emit(f"Unreadable probe result: {text[:200]}")
                return
            if _kind in (linuxcnc.NML_ERROR, linuxcnc.OPERATOR_ERROR):
                # A failed resume move (M6 aborted, a limit...) must not
                # be followed by the program.
                self.cancel_resume(f"The resume sequence failed: {text[:200]}")
                self._set_error_pin(True)
            self.errorReceived.emit(text)

    def _set_error_pin(self, on):
        if on != self._error_on:
            self._error_on = on
            from . import ui_hal  # noqa: PLC0415 - hal needs a running HAL
            ui_hal.set_error(on)

    def _clear_error_pin(self):
        """lyemna-ui.error goes off when the operator acts on the error:
        the machine turned on (Reset) or a program / MDI started. Read on
        the edge, so an error raised while the machine stays on keeps the
        light on until then."""
        on = self._stat.task_state == linuxcnc.STATE_ON
        busy = self._stat.interp_state != linuxcnc.INTERP_IDLE
        if (on and not self._was_on) or (busy and not self._was_busy):
            self._set_error_pin(False)
        self._was_on, self._was_busy = on, busy

    def _ensure_mode(self, mode):
        if self._stat.task_mode != mode:
            self._cmd.mode(mode)
            self._cmd.wait_complete()

    def machine_on(self):
        # Mirrors the real STATE_ESTOP_RESET+STATE_ON pair below: turning
        # power on also clears a trip, same as AXIS's ON button.
        if self._simulated:
            self._sim_estopped = False
            self._sim_machine_on = True
            self._emit_sim_position()
            return
        self._run(lambda: (
            self._cmd.state(linuxcnc.STATE_ESTOP_RESET),
            self._cmd.wait_complete(),
            self._cmd.state(linuxcnc.STATE_ON),
            self._cmd.wait_complete(),
        ))

    def machine_off(self):
        if self._simulated:
            self._sim_machine_on = False
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.state(linuxcnc.STATE_OFF))

    def estop(self):
        # No mode/state gating: E-Stop must always be reachable.
        self.cancel_resume("E-Stop.")
        if self._simulated:
            self._sim_estopped = True
            self._sim_machine_on = False
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.state(linuxcnc.STATE_ESTOP))

    def estop_reset(self):
        if self._simulated:
            self._sim_estopped = False
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.state(linuxcnc.STATE_ESTOP_RESET))

    def home(self, joint=-1):
        # joint=-1 means "home all axes" (the Home button, X/Y/Z only -
        # an extra axis is never included in "all", it must be homed
        # explicitly via its own Home button); a specific joint index
        # (matching AXES, e.g. 0=X, 1=Y, 2=Z, 3=A) homes just that one,
        # e.g. from a per-axis Home button.
        if self._simulated:
            axis = AXES[joint] if joint != -1 else None
            # Homing takes a moment in simulation too, so the Home buttons'
            # homing colour shows (the moves themselves still jump).
            homing = (axis,) if axis is not None else tuple(a for a in _XYZ if a in self.axes)
            self._set_homing(homing)
            QTimer.singleShot(_SIM_HOMING_MS, lambda: self._finish_sim_home(joint))
            return

        # `joint` is an axis index; LinuxCNC homes joints. The axis' first
        # joint is enough on a gantry: its other joints share a negative
        # HOME_SEQUENCE, so LinuxCNC homes them all together.
        target = -1 if joint == -1 else self._joints_for(AXES[joint])[0]

        def action():
            self._ensure_mode(linuxcnc.MODE_MANUAL)
            self._cmd.teleop_enable(False)
            self._cmd.home(target)
        self._run(action)

    def _finish_sim_home(self, joint):
        axis = AXES[joint] if joint != -1 else None
        if axis is not None and axis not in _XYZ:
            self._sim_extra_position[axis] = 0.0
            self._sim_extra_homed[axis] = True
        else:
            # Like LinuxCNC: once homed, the machine position is the
            # ini's HOME; _sim_position is work-relative (machine - g5x).
            g5x = self._sim_workspace_offsets[self._sim_workspace]
            joints = range(3) if joint == -1 else (joint,)
            for j in joints:
                home = self._home_position.get(_XYZ[j], 0.0)
                self._sim_position[j] = home - g5x[j]
                self._sim_homed[j] = True
        self._set_homing(())
        self._emit_sim_position()

    def _joints_for(self, axis):
        return self._axis_joints.get(axis, (AXES.index(axis),))

    def _axis_homed(self, axis):
        # stat.homed is per joint: an axis is homed once all its joints are.
        return all(self._stat.homed[j] for j in self._joints_for(axis))

    def jog_start(self, axis_letter, direction, velocity=20.0):
        # Press-and-hold continuous jog, as opposed to jog_increment's
        # single click-to-move. In simulated mode, position advances by
        # velocity * (poll interval) once per poll tick - see
        # _advance_sim_jog(), called from _poll() - rather than moving
        # immediately here; a real interpolator would ramp/tick the same
        # way, not teleport on button-down.
        if self._simulated:
            self._sim_jogging[axis_letter] = direction * velocity
            return

        def action():
            self._ensure_mode(linuxcnc.MODE_MANUAL)
            self._cmd.teleop_enable(True)
            index = AXES.index(axis_letter)
            self._cmd.jog(linuxcnc.JOG_CONTINUOUS, 0, index, direction * velocity)
        self._run(action)

    def jog_stop(self, axis_letter):
        if self._simulated:
            self._sim_jogging.pop(axis_letter, None)
            return

        def action():
            index = AXES.index(axis_letter)
            self._cmd.jog(linuxcnc.JOG_STOP, 0, index)
        self._run(action)

    def _advance_sim_jog(self):
        if not self._sim_jogging:
            return
        step_s = _POLL_INTERVAL_MS / 1000.0
        for axis_letter, velocity in self._sim_jogging.items():
            delta = velocity * step_s
            if axis_letter in _XYZ:
                self._sim_position[AXES.index(axis_letter)] += delta
            else:
                self._sim_extra_position[axis_letter] += delta

    def jog_increment(self, axis_letter, direction, distance, velocity=20.0):
        # A single click-to-move of exactly `distance` (the selected jog
        # step), as opposed to jog_start/jog_stop's press-and-hold
        # continuous motion - JOG_INCREMENT takes the move distance as an
        # extra final argument.
        if self._simulated:
            if axis_letter in _XYZ:
                index = AXES.index(axis_letter)
                self._sim_position[index] += direction * distance
            else:
                self._sim_extra_position[axis_letter] += direction * distance
            self._emit_sim_position()
            return

        def action():
            self._ensure_mode(linuxcnc.MODE_MANUAL)
            self._cmd.teleop_enable(True)
            index = AXES.index(axis_letter)
            self._cmd.jog(linuxcnc.JOG_INCREMENT, 0, index, direction * velocity, distance)
        self._run(action)

    def set_mdi_check(self, check, lines_check=None):
        """`check(line)` runs before every MDI line and returns None to send
        it or the reason to refuse it (the zones, zone_guard.py). Every MDI
        sender goes through mdi() or mdi_lines(), so this covers the MDI
        tab, the Terminal, the Go buttons and plugins alike.
        `lines_check(lines)` does the same for mdi_lines(), following the
        tool from the end of each line to the next."""
        self._mdi_check = check
        self._mdi_lines_check = lines_check

    def modal_state(self):
        """(incremental, inches, motion) the interpreter is in: G91, G20,
        and the motion mode 0-3 (G0..G3) a line without a G word uses. The
        simulation has no interpreter: G90, mm, G0."""
        if self._simulated or self._stat is None:
            return False, False, 0
        gcodes = tuple(self._stat.gcodes)
        # stat.gcodes holds the active G-codes times 10 (G91 = 910); slot 1
        # is the motion mode.
        motion = gcodes[1] // 10 if len(gcodes) > 1 and gcodes[1] in (0, 10, 20, 30) else 0
        return 910 in gcodes, 200 in gcodes, motion

    def mdi(self, line):
        """Send one MDI line. Returns False (and emits mdiRefused) when the
        MDI check refuses it."""
        check = getattr(self, "_mdi_check", None)
        if check is not None:
            reason = check(line)
            if reason:
                self.mdiRefused.emit(reason)
                return False
        if self._simulated:
            self._simulate_mdi(line)
            return True

        def action():
            self._ensure_mode(linuxcnc.MODE_MDI)
            self._cmd.mdi(line)
        self._run(action)
        return True

    def mdi_lines(self, lines, sim_moves=()):
        """Send MDI lines that run one after the other (LinuxCNC queues
        them). They are checked as one path before any is sent: checking
        each from the tool's position now would test a later line from the
        wrong start. Returns False (and emits mdiRefused) when refused.
        `sim_moves` (machine-coordinate {axis: value} dicts) stands in for
        the lines in the simulation, which has no interpreter."""
        lines = list(lines)
        lines_check = getattr(self, "_mdi_lines_check", None)
        check = getattr(self, "_mdi_check", None)
        reason = None
        if lines_check is not None:
            reason = lines_check(lines)
        elif check is not None:
            reason = next(filter(None, map(check, lines)), None)
        if reason:
            self.mdiRefused.emit(reason)
            return False
        if self._simulated:
            for move in sim_moves:
                self._sim_move_machine(move)
            return True

        def action():
            self._ensure_mode(linuxcnc.MODE_MDI)
            for line in lines:
                self._cmd.mdi(line)
        self._run(action)
        return True

    def _sim_move_machine(self, move):
        # _sim_position is work-relative (machine - g5x); the move is in
        # machine coordinates, like G53.
        g5x = self._sim_workspace_offsets[self._sim_workspace]
        for axis, value in move.items():
            if axis in _XYZ:
                index = AXES.index(axis)
                self._sim_position[index] = value - g5x[index]
        self._emit_sim_position()

    def _machine_z(self):
        """The spindle's Z in machine coordinates (what G53 moves)."""
        if self._simulated:
            return self._sim_position[2] + self._sim_workspace_offsets[self._sim_workspace][2]
        return float(self._stat.actual_position[2])

    def _home_targets(self):
        """The ini's HOME of X, Y and Z (LinuxCNC's default 0 for a joint
        that doesn't set one), or None if one isn't a usable number."""
        home = {a: self._home_position.get(a, 0.0) for a in _XYZ}
        if not all(isinstance(v, float) and math.isfinite(v) for v in home.values()):
            return None
        return home

    def go_to_home_position(self):
        """Rapid to the home position, Z first, then X and Y: lifting before
        travelling keeps the tool clear of the part and clamps (on a router
        Z homes up). G53, so neither the work offset nor the tool length
        changes where it goes. The caller checks that the axes are homed."""
        home = self._home_targets()
        if home is None:
            self.errorReceived.emit("Go to home: the ini's HOME values are not numbers.")
            return False
        return self.mdi_lines(
            [f"G90 G53 G0 Z{home['Z']:.4f}",
             f"G90 G53 G0 X{home['X']:.4f} Y{home['Y']:.4f}"],
            sim_moves=({"Z": home["Z"]}, {"X": home["X"], "Y": home["Y"]}),
        )

    def go_to_work_zero(self):
        """Rapid to X0 Y0 Z0 of the active work offset, Z first: up to the
        home Z, then X/Y, then down to Z0. Going straight to Z0 first would
        drag the tool across the stock top (Z0 is usually on it). The lift
        is skipped when the spindle is already above the home Z, so the
        tool never moves down before it travels."""
        home = self._home_targets()
        if home is None:
            self.errorReceived.emit("Go to XYZ0: the ini's HOME values are not numbers.")
            return False
        workspace = self._active_workspace()
        lines, sim_moves = [], []
        if self._machine_z() < home["Z"] - 1e-3:
            lines.append(f"G90 G53 G0 Z{home['Z']:.4f}")
            sim_moves.append({"Z": home["Z"]})
        lines += [f"G90 {workspace} G0 X0 Y0", f"G90 {workspace} G0 Z0"]
        if self._simulated:
            g5x = self._sim_workspace_offsets[self._sim_workspace]
            sim_moves += [{"X": g5x[0], "Y": g5x[1]}, {"Z": g5x[2]}]
        return self.mdi_lines(lines, sim_moves)

    def go_to_g30(self):
        """Rapid to the G30 position (parameters 5181-5183, saved with
        set_g30_position), Z first. G30.1 stores the spindle's machine
        position, which is what G53 moves to, so the first line puts Z where
        G30 will; G30 then moves X/Y (and any rotary axis it stored). Lines
        with stored positions can't be zone-checked (zone_guard.py)."""
        sim = self._sim_g30
        return self.mdi_lines(
            ["G90 G53 G0 Z#5183", "G90 G30"],
            sim_moves=({"Z": sim["Z"]}, {"X": sim["X"], "Y": sim["Y"]}),
        )

    def set_g30_position(self):
        """Store where the machine is now as the G30 position (G30.1).
        LinuxCNC keeps it in the parameter file, across restarts."""
        if self._simulated:
            g5x = self._sim_workspace_offsets[self._sim_workspace]
            self._sim_g30 = {a: self._sim_position[i] + g5x[i] for i, a in enumerate(_XYZ)}
            return True
        return self.mdi("G30.1")

    # Words of a simple G-code line, comments dropped.
    _SIM_WORD = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
    _SIM_COMMENT = re.compile(r"\([^)]*\)|;.*")

    def _simulate_move(self, line):
        """A plain move typed in MDI or sent by a macro ("G0 X100",
        "G91 G1 Y-5 F300", "G53 G0 Z0"): the position jumps to its end, as
        jogs do in the simulation. G90 / G91 are remembered. Lines that
        are not a plain move (G10, G28, G30, G92, G4, o-words, parameters)
        are left alone. Returns whether a move was made."""
        code = self._SIM_COMMENT.sub(" ", line).upper()
        if "#" in code or "[" in code or re.match(r"\s*O", code):
            return False
        words = self._SIM_WORD.findall(code)
        g_codes = {round(float(v), 1) for letter, v in words if letter == "G"}
        if 91 in g_codes:
            self._sim_incremental = True
        if 90 in g_codes:
            self._sim_incremental = False
        targets = {letter: float(v) for letter, v in words if letter in AXES}
        # (An arc just jumps to its end point, like every simulated move.)
        if not targets or g_codes & {10.0, 28.0, 30.0, 92.0, 4.0}:
            return False
        machine = 53 in g_codes
        g5x = self._sim_workspace_offsets[self._sim_workspace]
        for axis, value in targets.items():
            if axis in _XYZ:
                index = AXES.index(axis)
                if machine:
                    self._sim_position[index] = value - g5x[index]
                elif self._sim_incremental:
                    self._sim_position[index] += value
                else:
                    self._sim_position[index] = value
            elif self._sim_incremental and not machine:
                self._sim_extra_position[axis] += value
            else:
                self._sim_extra_position[axis] = value
        return True

    def _simulate_mdi(self, line):
        # Recognizes the touch-off form zero_axis() sends
        # ("G10 L20 P0 <axis><value>"), a bare work-offset select
        # ("G54".."G59.3"), and T/F/S/M3/M4/M5 words (updating the
        # simulated T/F/S readout - see toolChanged/feedChanged/
        # speedChanged) - enough to make Zero buttons, the workspace
        # switcher, and a T/F/S panel work in simulation; anything else
        # is a harmless no-op, same as other unrecognized MDI in the real
        # bridge would just do nothing visible to this simplified model.
        stripped = line.strip().upper()
        if stripped in ("G20", "G21"):
            # Program units (the top bar's unit button).
            self._last_units = "in" if stripped == "G20" else "mm"
            self.unitsChanged.emit(self._last_units)
            return
        if stripped in WORKSPACES:
            self._sim_workspace = stripped
            self._emit_sim_position()
            return

        touch_off = re.fullmatch(
            r"\s*G10\s+L20\s+P0\s+([" + "".join(AXES) + r"])([-+]?\d*\.?\d+)\s*",
            line, re.IGNORECASE,
        )
        if touch_off:
            axis_letter, value = touch_off.group(1).upper(), float(touch_off.group(2))
            if axis_letter in _XYZ:
                index = AXES.index(axis_letter)
                self._sim_position[index] = value
            else:
                self._sim_extra_position[axis_letter] = value
            self._emit_sim_position()
            return

        goto = re.fullmatch(
            r"\s*G90\s+(?:(?:G5[4-9](?:\.[1-3])?)\s+)?G0*0?\s+(["
            + "".join(AXES) + r"])([-+]?\d*\.?\d+)\s*",
            line, re.IGNORECASE,
        )
        if goto:
            # goto_axis_zero()'s "G90 <workspace> G0 <axis>0" (the
            # workspace word is optional here only because older calls
            # without it are still accepted) - moves (not touches off)
            # the given axis to that work-relative position. No real
            # interpolation in simulation (same simplification jog/home
            # already make), so the position just jumps there directly.
            axis_letter, value = goto.group(1).upper(), float(goto.group(2))
            if axis_letter in _XYZ:
                index = AXES.index(axis_letter)
                self._sim_position[index] = value
            else:
                self._sim_extra_position[axis_letter] = value
            self._emit_sim_position()
            return

        changed = self._simulate_move(line)
        # T<n>, or M61 Q<n> (set the spindle tool without a tool change).
        tool_match = re.search(r"\bT(\d+)\b", line, re.IGNORECASE) or re.search(
            r"\bM61\s*Q(\d+)\b", line, re.IGNORECASE
        )
        if tool_match:
            self._sim_tool_id = int(tool_match.group(1))
            # Diameter / length from the ini's tool table file, the way
            # LinuxCNC fills them on a real machine; 0 for a tool not in it.
            tool = self._sim_tool_from_table(self._sim_tool_id)
            self._sim_tool_diameter = tool.diameter if tool else 0.0
            self._sim_tool_zoffset = tool.z_offset if tool else 0.0
            changed = True

        feed_match = re.search(r"\bF([-+]?\d*\.?\d+)", line, re.IGNORECASE)
        if feed_match:
            self._sim_feed = float(feed_match.group(1))
            changed = True

        speed_match = re.search(r"\bS([-+]?\d*\.?\d+)", line, re.IGNORECASE)
        if speed_match:
            self._sim_speed = float(speed_match.group(1))
            changed = True

        if re.search(r"\bM0*3\b", line, re.IGNORECASE):
            self._sim_spindle_direction = 1
            changed = True
        elif re.search(r"\bM0*4\b", line, re.IGNORECASE):
            self._sim_spindle_direction = -1
            changed = True
        elif re.search(r"\bM0*5\b", line, re.IGNORECASE):
            self._sim_spindle_direction = 0
            changed = True

        if re.search(r"\bM0*7\b", line, re.IGNORECASE):
            self._sim_mist = True
            changed = True
        if re.search(r"\bM0*8\b", line, re.IGNORECASE):
            self._sim_flood = True
            changed = True
        if re.search(r"\bM0*9\b", line, re.IGNORECASE):
            self._sim_mist = self._sim_flood = False
            changed = True

        if changed:
            self._emit_sim_position()

    def _sim_tool_from_table(self, number):
        path = self.tool_table_path()
        if number <= 0 or path is None or not path.exists():
            return None
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            tool = parse_tool_line(line)
            if tool is not None and tool.number == number:
                return tool
        return None

    def zero_axis(self, axis_letter):
        # G10 L20 P0 <axis>0 sets the active work coordinate system's
        # offset so the given axis reads 0 at the machine's current
        # position - the standard LinuxCNC touch-off approach, as opposed
        # to a G92 offset (which behaves differently under G92.1/M2 resets).
        self.set_axis_position(axis_letter, 0.0)

    def goto_axis_zero(self, axis_letter):
        # Rapids the given axis to its work-coordinate zero (G0 <axis>0,
        # in modal G90 absolute mode) - unlike zero_axis()/
        # set_axis_position() (which redefine what "zero" means at the
        # machine's current position, a touch-off), this actually moves
        # the machine there. G90 is forced explicitly first since MDI
        # doesn't inherit whatever modal state a running program left
        # behind, and a G91 leftover would turn "<axis>0" into "don't
        # move" instead of "go to zero".
        #
        # The active work offset (G54..G59.3) is also forced explicitly
        # here rather than trusted to already be selected - each MDI call
        # runs as its own isolated interpreter invocation on a real
        # LinuxCNC session, and some task/interpreter builds don't carry
        # a previously-selected G5x word over into the next one, silently
        # falling back to the controller's power-on default (plain
        # machine coordinates/G54) instead of whatever the UI's Workspace
        # combo currently shows - sending it explicitly here means this
        # command is self-contained and always targets the workspace it
        # was actually asked for.
        workspace = self._active_workspace()
        self.mdi(f"G90 {workspace} G0 {axis_letter}0")

    def _active_workspace(self):
        """The work coordinate system (G54..G59.3) this bridge currently
        believes is active - tracks the same value the viewport's
        Workspace combo box shows (both ultimately read
        workspaceChanged), used to make an MDI command self-contained
        rather than relying on the interpreter's own carried-over modal
        state (see goto_axis_zero)."""
        if self._simulated:
            return self._sim_workspace
        return self._last_workspace or WORKSPACES[0]

    def set_axis_position(self, axis_letter, value):
        # Same G10 L20 touch-off as zero_axis, generalized to an arbitrary
        # DRO-typed value rather than always 0 - e.g. AXIS's clickable DRO.
        self.mdi(f"G10 L20 P0 {axis_letter}{value}")

    def set_workspace(self, workspace):
        # Selects the active work coordinate system (G54..G59.3) via MDI -
        # the standard LinuxCNC way to switch, same mechanism AXIS's
        # coordinate-system menu uses.
        if workspace not in WORKSPACES:
            return
        self.mdi(workspace)

    def set_feed_override(self, fraction):
        """Sets the live feed override (1.0 = 100%) - the same control a
        real pendant's feed-override dial drives, independent of the F
        word a program commands."""
        if self._simulated:
            self._sim_feed_override = fraction
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.feedrate(fraction))

    def set_spindle_override(self, fraction):
        """Sets the live spindle-speed override (1.0 = 100%), same
        reasoning as set_feed_override but for the S word."""
        if self._simulated:
            self._sim_speed_override = fraction
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.spindleoverride(fraction))

    def tool_table_path(self):
        """[EMCIO] TOOL_TABLE, resolved against the ini's directory the way
        LinuxCNC resolves it; None when the ini doesn't set one."""
        value = self.read_ini_value("EMCIO", "TOOL_TABLE")
        return self._ini_path.parent / value if value else None

    def reload_tool_table(self):
        """Make LinuxCNC re-read the tool table file after it was edited."""
        self._run(lambda: self._cmd.load_tool_table())

    def load_tool(self, number):
        # M6 changes to the tool, G43 applies its length offset from the
        # table - the usual pair after a tool change on a router.
        self.mdi(f"T{number} M6 G43")

    def unload_tool(self):
        # T0 M6 empties the spindle; G49 cancels the length offset G43 set.
        self.mdi("T0 M6 G49")

    def clear_spindle_tool(self):
        # M61 Q0 just records an empty spindle - no tool-change move - for a
        # tool taken out by hand; G49 cancels its length offset.
        self.mdi("M61 Q0 G49")

    def set_max_velocity(self, units_per_second):
        """Max velocity override - the cap every move (rapids too) runs at."""
        if self._simulated:
            self._sim_max_velocity = units_per_second
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.maxvel(units_per_second))

    def set_flood(self, on):
        # Direct coolant command (not MDI M8/M9), so flood and mist switch
        # independently - M9 would turn both off.
        if self._simulated:
            self._sim_flood = on
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.flood(linuxcnc.FLOOD_ON if on else linuxcnc.FLOOD_OFF))

    def set_mist(self, on):
        if self._simulated:
            self._sim_mist = on
            self._emit_sim_position()
            return
        self._run(lambda: self._cmd.mist(linuxcnc.MIST_ON if on else linuxcnc.MIST_OFF))

    def set_digital_output(self, index, on):
        """Switch motion.digital-out-<index> now (M64/M65) - the ATC's
        drawbar, rack and dedust valves, from the ATC page."""
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 63:
            raise ValueError(f"bad digital output number: {index!r}")
        if self._simulated:
            if index < len(self._sim_dout):
                self._sim_dout[index] = bool(on)
                self._emit_sim_position()
            return
        self.mdi(f"M{64 if on else 65} P{index}")

    def load_program(self, path):
        self._program_path = str(path)
        self._resume_copy = None

        def action():
            self._ensure_mode(linuxcnc.MODE_AUTO)
            self._cmd.program_open(str(path))
        self._run(action)

    def run_program(self, start_line=0):
        def action():
            self._ensure_mode(linuxcnc.MODE_AUTO)
            # A start-from-line copy still open (its run never started):
            # a plain run must be the real program, with all its lines.
            self._reopen_original()
            self._cmd.auto(linuxcnc.AUTO_RUN, start_line)
        self._run(action)

    def _reopen_original(self):
        if self._resume_copy is None:
            return
        self._resume_copy = None
        self._resume_copy_ran = False
        if self._program_path is not None:
            self._cmd.program_open(self._program_path)
            self._cmd.wait_complete()

    def _write_resume_copy(self, program):
        """Write `program` (resume.skip_safe_lines' lines) to the private
        temp folder, atomically; returns its path."""
        if self._resume_dir is None:
            # mkdtemp: owner-only (0700) - nobody else can swap the file
            # LinuxCNC is about to run.
            self._resume_dir = tempfile.mkdtemp(prefix="lyemna-resume-")
        stem = Path(self._program_path or "program").stem
        path = Path(self._resume_dir) / f"{stem}.resume.ngc"
        fd, tmp = tempfile.mkstemp(dir=self._resume_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("\n".join(program) + "\n")
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return str(path)

    def machine_snapshot(self):
        """The machine now, for the Start from line review
        (resume.MachineState)."""
        home_z = self._home_targets()
        home_z = home_z["Z"] if home_z is not None else None
        if self._simulated or self._stat is None:
            return MachineState(
                homed=all(self._sim_homed), machine_on=self._sim_machine_on,
                tool=self._sim_tool_id, spindle=self._sim_spindle_direction,
                speed=self._sim_speed, mist=self._sim_mist, flood=self._sim_flood,
                units=self._last_units or "mm", workspace=self._sim_workspace,
                position=tuple(self._sim_position), home_z=home_z,
            )
        stat = self._stat
        spindle = stat.spindle[0] if getattr(stat, "spindle", None) else {}
        gcodes = tuple(stat.gcodes)
        incremental, inches, _motion = self.modal_state()
        return MachineState(
            homed=all(self._axis_homed(axis) for axis in _XYZ),
            machine_on=stat.task_state == linuxcnc.STATE_ON,
            tool=int(stat.tool_in_spindle),
            spindle=int(spindle.get("direction", 0)) if spindle.get("enabled", False) else 0,
            speed=float(spindle.get("speed", 0.0)),
            mist=bool(stat.mist), flood=bool(stat.flood),
            units="inch" if inches else "mm", incremental=incremental,
            workspace=WORKSPACES[max(0, min(stat.g5x_index - 1, len(WORKSPACES) - 1))],
            tool_length_on=430 in gcodes or 431 in gcodes or 432 in gcodes,
            position=self._work_position(), home_z=home_z,
        )

    def run_from_line(self, lines, start_line, sim_moves=(), program=None):
        """Start from line: send the resume sequence `lines` (MDI), then
        run the program from `start_line` once LinuxCNC has finished them
        - interpreter idle, motion queue empty, last command done. A Stop,
        an E-Stop, the machine turned off or an error drops the start
        (resumeCancelled). Returns False when the MDI check refused the
        lines.

        `program`: the program's lines made safe to skip
        (resume.skip_safe_lines), when they differ from the file. LinuxCNC
        then runs that copy (same line numbers) and opens the program again
        once the run ends."""
        if isinstance(start_line, bool) or not isinstance(start_line, int) or start_line < 1:
            raise ValueError(f"bad start line: {start_line!r}")
        self._pending_resume = None
        copy = None
        if program is not None and not self._simulated and self._cmd is not None:
            # Written before anything moves: a full disk refuses the start.
            copy = self._write_resume_copy(program)
        if not self.mdi_lines(lines, sim_moves=sim_moves):
            return False
        if self._simulated or self._cmd is None:
            self.resumeStarted.emit(start_line)
            return True
        self._pending_resume = {
            "line": start_line,
            "serial": getattr(self._cmd, "serial", None),
            "idle_polls": 0,
            "copy": copy,
        }
        return True

    def cancel_resume(self, reason=""):
        if self._pending_resume is not None:
            self._pending_resume = None
            self.resumeCancelled.emit(reason)

    def _poll_resume(self):
        pending = self._pending_resume
        if pending is None:
            return
        stat = self._stat
        if stat.task_state != linuxcnc.STATE_ON:
            self.cancel_resume("The machine stopped before the program started.")
            return
        serial = pending["serial"]
        done = (
            stat.interp_state == linuxcnc.INTERP_IDLE
            and stat.queue == 0
            and (serial is None or stat.echo_serial_number >= serial)
            and stat.state == linuxcnc.RCS_DONE
        )
        # Two quiet polls in a row: a move about to be queued between two
        # MDI lines can't pass for the end.
        pending["idle_polls"] = pending["idle_polls"] + 1 if done else 0
        if pending["idle_polls"] < 2:
            return
        self._pending_resume = None
        copy = pending.get("copy")
        if copy is None:
            self.run_program(pending["line"])
        else:
            def action():
                self._ensure_mode(linuxcnc.MODE_AUTO)
                self._cmd.program_open(copy)
                self._cmd.wait_complete()
                self._resume_copy = copy
                self._resume_copy_ran = False
                self._cmd.auto(linuxcnc.AUTO_RUN, pending["line"])
            self._run(action)
        self.resumeStarted.emit(pending["line"])

    def pause_program(self):
        self._run(lambda: self._cmd.auto(linuxcnc.AUTO_PAUSE))

    def resume_program(self):
        self._run(lambda: self._cmd.auto(linuxcnc.AUTO_RESUME))

    def abort_program(self):
        # No mode gating, same reasoning as E-Stop: must always be reachable.
        self.cancel_resume("Stopped.")
        self._run(lambda: self._cmd.abort())

    def _run(self, action):
        if self._cmd is None:
            return
        try:
            action()
        except _TRANSIENT_ERRORS as exc:
            self.errorReceived.emit(str(exc))

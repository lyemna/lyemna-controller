# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The machine description the setup wizard fills in and the generator
writes a LinuxCNC configuration from (no Qt). A plain dict (JSON v1, see
docs/dev/machine-setup.md), so it is saved and read back as it is, and
`clean` checks every value: a profile file is input like any other.

Joints follow the axes: each motor of each axis, in order, is one joint
(a gantry's two Y motors are two joints of axis Y). Nothing here is
specific to three axes or to one machine: the type gives the defaults
and the 3D shapes, the axes list says what is there."""

import copy
import math
import re

from .. import hal_lcec
from . import scales

VERSION = 1
UNITS = ("mm", "inch")
LINEAR_LETTERS = "XYZ"
ROTARY_LETTERS = "ABC"
MAX_MOTORS_PER_AXIS = 2
MAX_AXES = 6
MAX_JOINTS = 9                  # LinuxCNC's own limit (EMCMOT_MAX_JOINTS)
MAX_TRAVEL = 100000.0           # mm (or degrees): a sanity bound, not a machine's
MAX_NAME = 40
CONNECTIONS = ("sim", "ethercat", "parport", "mesa")
# What each connection is, for the wizard (and why one is not there yet).
CONNECTION_TITLES = {
    "sim": "Simulation (no machine)",
    "ethercat": "EtherCAT (drives and I/O terminals)",
    "parport": "Parallel port (step / direction)",
    "mesa": "Mesa card (7i96S, 7i76E)",
}
SPINDLES = ("none", "onoff", "analog", "pwm")
LIMITS = ("none", "home", "home_limit")      # per motor: no switch, home only, home + min limit
LIMIT_SIDES = ("min", "max", "both")         # where a separate limit switch (overtravel) is
_PIN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,99}$")
_NAME = re.compile(r"^[^\x00-\x1f\x7f]{1,40}$")
_HEX = re.compile(r"^0x[0-9a-fA-F]{1,8}$")
_TERMINAL = re.compile(r"^[A-Z]{2}[0-9]{4}(-[0-9]{4})?$")

# EtherCAT servo drives the wizard knows (vendor / product ids, as the
# lcec XML wants them). Their counts per turn are not here on purpose: it
# depends on the drive's electronic gear setting, so the wizard asks.
DRIVES = {
    "leadshine_el7": {"title": "Leadshine EL7-EC", "vid": "0x00004321", "pid": "0x000010da"},
}

# The machine types: their title, axes (the first letter the "long" one
# on a gantry), which axis a second motor (gantry) usually drives, the
# default travel (min, max) per axis and what the 3D picture is.
TYPES = {
    "router_moving_gantry": {
        "title": "Router: moving gantry",
        "help": "The gantry rides along the machine on two rails (Y); the bed stays still. Most routers.",
        "axes": "XYZ", "gantry": "Y",
        "travel": {"X": (0.0, 1200.0), "Y": (-2400.0, 0.0), "Z": (-150.0, 0.0)},
        "tool": "spindle",
    },
    "router_fixed_gantry": {
        "title": "Router: fixed gantry",
        "help": "The gantry is fixed to the frame; the table moves under it (Y). Small, stiff routers.",
        "axes": "XYZ", "gantry": "",
        "travel": {"X": (0.0, 600.0), "Y": (-400.0, 0.0), "Z": (-120.0, 0.0)},
        "tool": "spindle",
    },
    "mill": {
        "title": "Mill",
        "help": "A column with the head (Z); the table moves in X and Y. Bed mills, knee mills, VMCs.",
        "axes": "XYZ", "gantry": "",
        "travel": {"X": (0.0, 500.0), "Y": (-300.0, 0.0), "Z": (-350.0, 0.0)},
        "tool": "spindle",
    },
    "lathe": {
        "title": "Lathe",
        "help": "The part turns in the chuck; the tool moves along it (Z) and across it (X).",
        "axes": "XZ", "gantry": "",
        "travel": {"X": (-100.0, 10.0), "Z": (-500.0, 0.0)},
        "tool": "turret",
    },
    "plasma": {
        "title": "Plasma table",
        "help": "A moving gantry over a slat table, with a torch that rises and falls (Z).",
        "axes": "XYZ", "gantry": "Y",
        "travel": {"X": (0.0, 1500.0), "Y": (-3000.0, 0.0), "Z": (-80.0, 0.0)},
        "tool": "torch",
    },
}


class ProfileError(ValueError):
    """A profile value that doesn't fit, with where it is."""


# -- defaults -------------------------------------------------------------------

def default_motor(output=0):
    return {
        "output": output,               # the drive / step generator it is on (0 = the first)
        # A stepper: 200 full steps x 8 microsteps; a servo: its encoder counts.
        "counts_per_rev": 1600,
        "motor_teeth": 1,
        "screw_teeth": 1,
        "pitch": 5.0,                   # mm per screw turn (or pinion turn on a rack)
        "reverse": False,
        "home_input": {"pin": "", "invert": False},
        "limit": "home",               # none | home | home_limit (the home switch is the min limit too)
        # A limit switch of its own (an overtravel at the other end, or
        # both ends wired in series), besides the home switch.
        "limit_input": {"pin": "", "invert": False},
        "limit_side": "max",
    }


def default_axis(letter, low, high, output=0):
    rotary = letter in ROTARY_LETTERS
    return {
        "letter": letter,
        "min": low,
        "max": high,
        "max_velocity": 360.0 if rotary else 50.0,      # units per second
        "max_acceleration": 720.0 if rotary else 200.0,
        "motors": [default_motor(output)],
        "home": {
            # Where the home switch is in machine coordinates (the ini's
            # HOME_OFFSET: it may be just outside the travel), where the
            # axis goes after homing (HOME, inside the travel), and the
            # speeds (sign: the direction of the search). Z homes first, up.
            "switch_position": high if letter == "Z" else low,
            "final_position": high if letter == "Z" else low,
            "search_velocity": 10.0 if letter == "Z" else -10.0,
            "latch_velocity": 2.0 if letter == "Z" else -2.0,
            "sequence": 0 if letter == "Z" else 1,
        },
    }


def defaults(machine_type="router_moving_gantry", name="My machine"):
    """A complete profile for `machine_type`, ready to be changed."""
    if machine_type not in TYPES:
        raise ProfileError(f"No machine type {machine_type!r}.")
    spec = TYPES[machine_type]
    axes = []
    output = 0
    for letter in spec["axes"]:
        low, high = spec["travel"][letter]
        axis = default_axis(letter, low, high, output)
        output += 1
        if letter == spec["gantry"]:
            axis["motors"].append(default_motor(output))
            output += 1
            axis["home"]["sequence"] = -2           # both motors together: squaring
        axes.append(axis)
    return {
        "version": VERSION,
        "name": name,
        "type": machine_type,
        "units": "mm",
        "axes": axes,
        "connection": {"kind": "sim", "cycle_ns": 1000000, "drives": [], "terminals": []},
        "spindle": {"kind": "onoff" if spec["tool"] != "torch" else "none", "max_rpm": 24000.0,
                    "min_rpm": 0.0, "on_output": "", "speed_output": "", "max_volts": 10.0},
        "probe": {"probe_input": {"pin": "", "invert": False}, "tls_input": {"pin": "", "invert": False}},
        "safety": {"estop_input": {"pin": "", "invert": False}, "bus_check": True, "z_brake_output": ""},
        "coolant": {"mist_output": "", "flood_output": ""},
    }


# -- checking ---------------------------------------------------------------------

def _num(value, where, low=-MAX_TRAVEL, high=MAX_TRAVEL):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ProfileError(f"{where}: a number, please.")
    if not low <= value <= high:
        raise ProfileError(f"{where} must be {low:g} to {high:g}.")
    return float(value)


def _int(value, where, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ProfileError(f"{where} must be a whole number from {low} to {high}.")
    return value


def _bool(value, where):
    if not isinstance(value, bool):
        raise ProfileError(f"{where}: yes or no (true / false).")
    return value


def _choice(value, choices, where):
    if value not in choices:
        raise ProfileError(f"{where}: one of {', '.join(choices)}.")
    return value


def _pin(value, where):
    """A HAL pin name, or "" (none). Plain characters only: it goes into
    a HAL file."""
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or not _PIN.match(value):
        raise ProfileError(f"{where}: a HAL pin name (letters, digits, . _ -).")
    return value


def _input(value, where):
    if value in (None, ""):
        return {"pin": "", "invert": False}
    if not isinstance(value, dict):
        raise ProfileError(f"{where}: an input (pin and invert).")
    return {"pin": _pin(value.get("pin"), f"{where} pin"), "invert": _bool(value.get("invert", False), f"{where} invert")}


def _motor(m, where):
    if not isinstance(m, dict):
        raise ProfileError(f"{where} is not a motor.")
    out = {
        "output": _int(m.get("output", 0), f"{where} output", 0, 63),
        "counts_per_rev": _num(m.get("counts_per_rev"), f"{where} counts per turn", 1, 1e9),
        "motor_teeth": _num(m.get("motor_teeth", 1), f"{where} motor teeth", 1e-3, 10000),
        "screw_teeth": _num(m.get("screw_teeth", 1), f"{where} screw teeth", 1e-3, 10000),
        "pitch": _num(m.get("pitch"), f"{where} pitch", 1e-4, 100000),
        "reverse": _bool(m.get("reverse", False), f"{where} reverse"),
        "home_input": _input(m.get("home_input"), f"{where} home switch"),
        "limit": _choice(m.get("limit", "home"), LIMITS, f"{where} switches"),
        "limit_input": _input(m.get("limit_input"), f"{where} limit switch"),
        "limit_side": _choice(m.get("limit_side", "max"), LIMIT_SIDES, f"{where} limit switch side"),
    }
    return out


def _axis(a, where):
    if not isinstance(a, dict):
        raise ProfileError(f"{where} is not an axis.")
    letter = a.get("letter")
    if not isinstance(letter, str) or len(letter) != 1 or letter not in LINEAR_LETTERS + ROTARY_LETTERS:
        raise ProfileError(f"{where}: its letter is one of X Y Z A B C.")
    where = f"Axis {letter}"
    low, high = _num(a.get("min"), f"{where} min"), _num(a.get("max"), f"{where} max")
    if high - low <= 0:
        raise ProfileError(f"{where}: max must be more than min.")
    motors = a.get("motors")
    if not isinstance(motors, list) or not 1 <= len(motors) <= MAX_MOTORS_PER_AXIS:
        raise ProfileError(f"{where}: 1 or {MAX_MOTORS_PER_AXIS} motors.")
    home = a.get("home") or {}
    if not isinstance(home, dict):
        raise ProfileError(f"{where}: bad homing.")
    out = {
        "letter": letter, "min": low, "max": high,
        "max_velocity": _num(a.get("max_velocity"), f"{where} max speed", 1e-3, 100000),
        "max_acceleration": _num(a.get("max_acceleration"), f"{where} acceleration", 1e-3, 1000000),
        "motors": [_motor(m, f"{where} motor {n}") for n, m in enumerate(motors, 1)],
        "home": {
            "switch_position": _num(home.get("switch_position", low), f"{where} home switch position"),
            "final_position": _num(home.get("final_position", low), f"{where} position after homing"),
            "search_velocity": _num(home.get("search_velocity", -10.0), f"{where} search speed", -10000, 10000),
            "latch_velocity": _num(home.get("latch_velocity", -2.0), f"{where} latch speed", -10000, 10000),
            "sequence": _int(home.get("sequence", 0), f"{where} home order", -9, 9),
        },
    }
    if not low <= out["home"]["final_position"] <= high:
        raise ProfileError(f"{where}: the position after homing must be inside the travel ({low:g} to {high:g}).")
    if out["home"]["search_velocity"] and out["home"]["latch_velocity"] == 0:
        raise ProfileError(f"{where}: a latch speed, please (it finds the switch edge slowly).")
    return out


def clean(data):
    """`data` checked and normalized (every key, numbers as floats);
    ProfileError naming the first thing that doesn't fit."""
    if not isinstance(data, dict):
        raise ProfileError("The machine description is not an object.")
    if data.get("version", VERSION) != VERSION:
        raise ProfileError(f"Machine description version {data.get('version')!r}: this controller reads {VERSION}.")
    name = data.get("name", "")
    if not isinstance(name, str) or not _NAME.match(name.strip() or "?") or len(name) > MAX_NAME:
        raise ProfileError(f"The machine's name: plain text, up to {MAX_NAME} characters.")
    machine_type = _choice(data.get("type"), tuple(TYPES), "Machine type")
    axes = data.get("axes")
    if not isinstance(axes, list) or not 1 <= len(axes) <= MAX_AXES:
        raise ProfileError(f"1 to {MAX_AXES} axes.")
    axes = [_axis(a, f"Axis {n}") for n, a in enumerate(axes, 1)]
    letters = [a["letter"] for a in axes]
    if len(set(letters)) != len(letters):
        raise ProfileError("Each axis letter once.")
    if sum(len(a["motors"]) for a in axes) > MAX_JOINTS:
        raise ProfileError(f"At most {MAX_JOINTS} motors (LinuxCNC's joints).")
    conn = data.get("connection") or {}
    if not isinstance(conn, dict):
        raise ProfileError("Bad connection.")
    drives = conn.get("drives", [])
    terminals = conn.get("terminals", [])
    if not isinstance(drives, list) or not isinstance(terminals, list) or len(drives) + len(terminals) > 64:
        raise ProfileError("Connection: lists of up to 64 drives and terminals.")
    connection = {
        "kind": _choice(conn.get("kind", "sim"), CONNECTIONS, "Connection"),
        "cycle_ns": _int(conn.get("cycle_ns", 1000000), "Servo cycle (ns)", 250000, 10000000),
        "drives": [_drive(d, f"Drive {n}") for n, d in enumerate(drives, 1)],
        "terminals": [_terminal(t, f"Terminal {n}") for n, t in enumerate(terminals, 1)],
    }
    sp = data.get("spindle") or {}
    if not isinstance(sp, dict):
        raise ProfileError("Bad spindle.")
    spindle = {
        "kind": _choice(sp.get("kind", "none"), SPINDLES, "Spindle"),
        "max_rpm": _num(sp.get("max_rpm", 24000.0), "Spindle max speed", 1, 200000),
        "min_rpm": _num(sp.get("min_rpm", 0.0), "Spindle min speed", 0, 200000),
        "on_output": _pin(sp.get("on_output"), "Spindle on output"),
        "speed_output": _pin(sp.get("speed_output"), "Spindle speed output"),
        "max_volts": _num(sp.get("max_volts", 10.0), "Spindle full-speed volts", 0.1, 24),
    }
    probe = data.get("probe") or {}
    safety = data.get("safety") or {}
    coolant = data.get("coolant") or {}
    if not all(isinstance(x, dict) for x in (probe, safety, coolant)):
        raise ProfileError("Bad probe, safety or coolant.")
    return {
        "version": VERSION, "name": name.strip() or "My machine", "type": machine_type,
        "units": _choice(data.get("units", "mm"), UNITS, "Units"),
        "axes": axes, "connection": connection, "spindle": spindle,
        "probe": {"probe_input": _input(probe.get("probe_input"), "Probe"),
                  "tls_input": _input(probe.get("tls_input"), "Tool setter")},
        "safety": {"estop_input": _input(safety.get("estop_input"), "E-stop"),
                   "bus_check": _bool(safety.get("bus_check", True), "Bus check"),
                   "z_brake_output": _pin(safety.get("z_brake_output"), "Z brake output")},
        "coolant": {"mist_output": _pin(coolant.get("mist_output"), "Mist output"),
                    "flood_output": _pin(coolant.get("flood_output"), "Flood output")},
    }


def _drive(d, where):
    if not isinstance(d, dict):
        raise ProfileError(f"{where} is not a drive.")
    vid, pid = d.get("vid", ""), d.get("pid", "")
    if not isinstance(vid, str) or not _HEX.match(vid) or not isinstance(pid, str) or not _HEX.match(pid):
        raise ProfileError(f"{where}: vendor and product ids as 0x hex numbers.")
    name = d.get("name", "")
    if not isinstance(name, str) or len(name) > 60 or any(ord(c) < 32 for c in name):
        raise ProfileError(f"{where}: its name is plain text.")
    return {"slave": _int(d.get("slave", 0), f"{where} position", 0, 63), "vid": vid.lower(), "pid": pid.lower(),
            "name": name}


def _terminal(t, where):
    if not isinstance(t, dict) or not isinstance(t.get("type"), str) or not _TERMINAL.match(t["type"]):
        raise ProfileError(f"{where}: a Beckhoff type such as EL1008.")
    return {"slave": _int(t.get("slave", 0), f"{where} position", 0, 63), "type": t["type"]}


# -- what the profile means ------------------------------------------------------------

def joints(profile):
    """[(joint number, axis, motor index)] in joint order."""
    out = []
    for axis in profile["axes"]:
        for k, _motor in enumerate(axis["motors"]):
            out.append((len(out), axis, k))
    return out


def coordinates(profile):
    """The kinematics' coordinates: each axis letter once per motor (XYYZ)."""
    return "".join(axis["letter"] * len(axis["motors"]) for axis in profile["axes"])


def kinematics(profile):
    coords = coordinates(profile)
    repeated = len(set(coords)) != len(coords)
    return f"trivkins coordinates={coords}" + (" kinstype=BOTH" if repeated else "")


def scale(motor):
    return scales.counts_per_unit(motor["counts_per_rev"], motor["motor_teeth"], motor["screw_teeth"],
                                  motor["pitch"], motor["reverse"])


def is_lathe(profile):
    return profile["type"] == "lathe"


def axis(profile, letter):
    return next((a for a in profile["axes"] if a["letter"] == letter), None)


def problems(profile):
    """[(level, text)] for the review: "error" stops Write, "warning" is
    to read before the first run."""
    out = []
    real = profile["connection"]["kind"] != "sim"
    if real and not profile["safety"]["estop_input"]["pin"]:
        out.append(("error", "No E-stop input: a real machine needs its E-stop chain wired to the controller."))
    used = {}
    for joint, axis_, k in joints(profile):
        motor = axis_["motors"][k]
        name = f"{axis_['letter']}{k + 1 if len(axis_['motors']) > 1 else ''}"
        if real:
            used.setdefault(motor["output"], []).append(name)
        if motor["limit"] != "none" and not motor["home_input"]["pin"] and real:
            out.append(("warning", f"{name}: no home switch input chosen; it homes where it stands."))
    for output, names in used.items():
        if len(names) > 1:
            out.append(("error", f"Motors {' and '.join(names)} are on the same output ({output + 1})."))
    for axis_ in profile["axes"]:
        if len(axis_["motors"]) > 1 and axis_["home"]["sequence"] >= 0:
            out.append(("warning", f"Axis {axis_['letter']}: two motors homed with a positive order don't square "
                                   "the gantry: use a negative order (-1, -2...)."))
        scales_ = {abs(scale(m)) for m in axis_["motors"]}
        if len(scales_) > 1:
            out.append(("warning", f"Axis {axis_['letter']}: its motors have different counts per unit."))
    kind = profile["connection"]["kind"]
    if kind == "ethercat":
        drives = {d["slave"] for d in profile["connection"]["drives"]}
        terminals = {t["slave"] for t in profile["connection"]["terminals"]}
        if drives & terminals:
            out.append(("error", "A drive and a terminal are at the same bus position."))
        for joint, axis_, k in joints(profile):
            name = f"{axis_['letter']}{k + 1 if len(axis_['motors']) > 1 else ''}"
            if axis_["motors"][k]["output"] not in drives:
                out.append(("error", f"{name}: no drive at bus position {axis_['motors'][k]['output']}."))
    for axis_ in profile["axes"]:
        if len(axis_["motors"]) > 1 and axis_["home"]["sequence"] < 0 and real and \
                not all(m["home_input"]["pin"] for m in axis_["motors"]):
            out.append(("error", f"Axis {axis_['letter']}: squaring a gantry needs a home switch on each motor."))
    out.extend(_pin_problems(profile))
    if profile["spindle"]["min_rpm"] > profile["spindle"]["max_rpm"]:
        out.append(("error", "The spindle's min speed is over its max."))
    if real:
        out.append(("warning", "Before the first move: check each motor's direction at low speed, each switch, "
                               "and that the E-stop stops everything."))
    return out


def input_uses(profile):
    """[(what, input dict)] of every input the profile wires."""
    out = []
    for joint, axis_, k in joints(profile):
        motor = axis_["motors"][k]
        name = f"{axis_['letter']}{k + 1 if len(axis_['motors']) > 1 else ''}"
        out.append((f"{name} home switch", motor["home_input"]))
        out.append((f"{name} limit switch", motor["limit_input"]))
    out.append(("Probe", profile["probe"]["probe_input"]))
    out.append(("Tool setter", profile["probe"]["tls_input"]))
    out.append(("E-stop", profile["safety"]["estop_input"]))
    return [(what, i) for what, i in out if i["pin"]]


def output_uses(profile):
    """[(what, pin)] of every output the profile wires."""
    sp, co = profile["spindle"], profile["coolant"]
    out = [("Spindle on", sp["on_output"] if sp["kind"] != "none" else ""),
           ("Spindle speed", sp["speed_output"] if sp["kind"] in ("analog", "pwm") else ""),
           ("Mist", co["mist_output"]), ("Flood", co["flood_output"]),
           ("Z brake", profile["safety"]["z_brake_output"])]
    return [(what, pin) for what, pin in out if pin]


def _pin_problems(profile):
    out = []
    seen = {}
    for what, inp in input_uses(profile):
        other = seen.get(inp["pin"])
        if other and other[1] != inp["invert"]:
            out.append(("error", f"{what} and {other[0]} use input {inp['pin']} with opposite inversion."))
        seen.setdefault(inp["pin"], (what, inp["invert"]))
    used = {}
    for what, pin in output_uses(profile):
        if pin in used:
            out.append(("error", f"{what} and {used[pin]} are on the same output {pin}."))
        used.setdefault(pin, what)
    if profile["connection"]["kind"] == "ethercat":
        known_in, known_out, known_analog = set(inputs(profile)), set(outputs(profile)), set(analog_outputs(profile))
        for what, inp in input_uses(profile):
            if inp["pin"] not in known_in:
                out.append(("warning", f"{what}: {inp['pin']} is not an input of the terminals listed."))
        for what, pin in output_uses(profile):
            if pin not in (known_analog if what == "Spindle speed" else known_out):
                out.append(("warning", f"{what}: {pin} is not an output of the terminals listed."))
    return out


def _terminal_pins(profile, prefix, suffix=""):
    pins = []
    if profile["connection"]["kind"] != "ethercat":
        return pins
    for t in profile["connection"]["terminals"]:
        for name, _kind, _dir in hal_lcec.terminal_pins(t["type"]):
            if re.match(prefix + r"\d+" + re.escape(suffix) + "$", name):
                pins.append(f"lcec.0.{t['slave']}.{name}")
    return pins


def inputs(profile):
    """The digital input pins the connection has (for the wizard's lists)."""
    return _terminal_pins(profile, "din-")


def outputs(profile):
    """The digital output pins the connection has."""
    return _terminal_pins(profile, "dout-")


def analog_outputs(profile):
    """The analog output pins (spindle speed) the connection has."""
    return _terminal_pins(profile, "aout-", "-value")


def joint_name(axis_, k):
    """X, Y1 / Y2 on a gantry: how a motor is named to the user."""
    return f"{axis_['letter']}{k + 1 if len(axis_['motors']) > 1 else ''}"


def copy_of(profile):
    return copy.deepcopy(profile)

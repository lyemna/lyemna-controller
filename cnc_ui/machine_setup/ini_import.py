# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""An existing LinuxCNC configuration read back into a machine profile
(no Qt), as far as it can be: the ini says the axes, travel, speeds and
homing; the HAL files say which drive each joint is on, its scale, and
which input or output each switch, probe, spindle and E-stop is; the
EtherCAT XML says the drives and terminals on the bus.

HAL wires a switch through logic (not, and2, or2, timedelay, scale...),
so an input is followed back through those to the pin of the hardware:
`joint.0.home-sw-in` <- not.0.out <- not.0.in <- lcec.0.5.din-0 is
din-0, inverted. Nothing is run: the files are only read, and a value
that can't be worked out keeps the machine type's default (listed in
the notes for the review).

The ini stays the reference: a profile the wizard saved next to it
(machine_setup.json) gives what an ini can't say (the screw pitch
apart from the counts per turn, pulleys), and the ini's own values are
laid over it."""

import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .. import hal_catalog as cat
from .. import hal_graph
from .. import hal_lcec
from . import profile as prof
from .generate import PROFILE_FILE

MAX_PROFILE_BYTES = 200_000
MAX_DEPTH = 24

# Logic HAL passes a signal through: (its output pin, its inputs).
# A `not` inverts, an `xor2` with one input set to 1 inverts too.
_PASS = {
    "not": ("out", ("in",)),
    "and2": ("out", ("in0", "in1")),
    "or2": ("out", ("in0", "in1")),
    "xor2": ("out", ("in0", "in1")),
    "timedelay": ("out", ("in",)),
    "scale": ("out", ("in",)),
    "lowpass": ("out", ("in",)),
    "limit1": ("out", ("in",)),
    "debounce": ("out", ("in",)),
}

# Pins of the drivers the import knows, by name: (pattern, direction).
_GUESS = (
    (re.compile(r"^parport\.\d+\.pin-\d+-out(-invert)?$"), "in"),
    (re.compile(r"^parport\.\d+\.pin-\d+-in(-not)?$"), "out"),
    (re.compile(r"^hm2_[^.]+\.\d+\.gpio\.\d+\.in(_not)?$"), "out"),
    (re.compile(r"^hm2_[^.]+\.\d+\.gpio\.\d+\.out$"), "in"),
    (re.compile(r"^hm2_[^.]+\.\d+\.inmux\.\d+\.input-\d+(-not)?$"), "out"),
    (re.compile(r"^hm2_[^.]+\.\d+\.7i\w+\.\d+\.\d+\.input-\d+(-not)?$"), "out"),
    (re.compile(r"^hm2_[^.]+\.\d+\.7i\w+\.\d+\.\d+\.output-\d+$"), "in"),
    (re.compile(r"^hm2_[^.]+\.\d+\.(stepgen|pwmgen)\.\d+\.[\w-]+$"), "in"),
    (re.compile(r"^(stepgen|pwmgen)\.\d+\.[\w-]+$"), "in"),
    (re.compile(r"^cia402\.\d+\.(pos-cmd|statusword|opmode-display|drv-actual-[\w-]+|enable)$"), "in"),
    (re.compile(r"^cia402\.\d+\.(pos-fb|controlword|opmode|drv-target-[\w-]+|stat-[\w-]+)$"), "out"),
    (re.compile(r"^esp32_io\.in-\d+(-not)?$"), "out"),
    (re.compile(r"^esp32_io\.out-\d+$"), "in"),
)
_MACHINE_SIDE = ("joint.", "axis.", "motion.", "iocontrol.", "spindle.", "halui.", "cia402.")
_BUS_STATE = re.compile(r"^lcec\.\d+\.(all-op|link-up|state-\w+|slaves-responding)$|\.slave-(online|oper|state-\w+)$")
_STEPGEN = re.compile(r"^(?:hm2_[^.]+\.\d+\.)?stepgen\.(\d+)\.position-cmd$")
_TARGET = re.compile(r"^lcec\.\d+\.([A-Za-z0-9_-]+)\.target-position$")
_ANALOG = re.compile(r"aout|pwmgen|\.value$|dac|analog", re.IGNORECASE)

# Screw pitches tried, most common first, and what makes a count "round":
# encoders are powers of two (2^17 .. 2^24) or round thousands, steppers
# 200 full steps x microsteps.
_PITCHES = (10.0, 5.0, 20.0, 4.0, 25.0, 2.5, 16.0, 2.0, 40.0, 8.0, 50.0, 1.0, 12.0, 15.0, 30.0, 3.0, 6.0, 32.0)


class ImportError_(ValueError):
    """An ini that can't be read at all."""


@dataclass
class Leaf:
    pin: str              # the pin the signal starts from
    invert: bool = False
    gain: float = 1.0     # what scale components multiply it by on the way
    path: list = field(default_factory=list)    # signals and instances passed


@dataclass
class ImportResult:
    profile: dict
    notes: list           # what couldn't be read, for the review


# -- the HAL ------------------------------------------------------------------

class HalWiring:
    """The nets, setp values and instances of a configuration's HAL files."""

    def __init__(self, files, ini, lcec_pins=None):
        self.instances = {}          # instance -> component
        self.loaded = set()          # every component loaded (loadrt / loadusr)
        self.signals = {}            # signal -> [pins]
        self.pin_signal = {}         # pin -> signal
        self.setp = {}               # pin -> value (text)
        self.lcec_xml = ""
        self.lcec_pins = dict(lcec_pins or {})
        for index, f in enumerate(files):
            if f.readable:
                for st in hal_graph.statements(f.lines, index, ini):
                    self._statement(st.words)

    def _statement(self, words):
        cmd = words[0]
        if cmd == "loadrt" and len(words) > 1:
            comp, insts, _how = hal_graph._load_instances(words)
            self.loaded.add(comp)
            for inst in insts or ():
                self.instances[inst] = comp
        elif cmd == "loadusr":
            rest = [w for w in words[1:] if not w.startswith("-")]
            if rest:
                self.loaded.add(rest[0])
            for word in rest:
                if word.lower().endswith(".xml") and not self.lcec_xml:
                    self.lcec_xml = word
        elif cmd == "net" and len(words) > 1:
            name = words[1]
            pins = self.signals.setdefault(name, [])
            for word in words[2:]:
                if word in ("=>", "<=", "<=>"):
                    continue
                if word not in pins:
                    pins.append(word)
                self.pin_signal[word] = name
        elif cmd in ("setp", "sets") and len(words) > 2:
            self.setp[words[1]] = words[2]

    def instance_of(self, pin):
        best = ""
        for inst in self.instances:
            if pin.startswith(inst + ".") and len(inst) > len(best):
                best = inst
        return best

    def direction(self, pin):
        """"in" / "out" (as HAL sees it: an "out" pin writes its signal)."""
        if pin in self.lcec_pins:
            return self.lcec_pins[pin][1]
        known = cat.system_pin(pin)
        if known:
            return known[1]
        inst = self.instance_of(pin)
        if inst:
            known = cat.component_pin(self.instances[inst], pin[len(inst) + 1:])
            if known:
                return known[1]
        for pattern, direction in _GUESS:
            if pattern.match(pin):
                return direction
        if pin.startswith("lcec."):
            if re.search(r"\.(din-\d+(-not)?|ain-\d+-\w+|actual-[\w-]+|cia-statusword|opmode-display)$", pin):
                return "out"
            if re.search(r"\.(dout-\d+|aout-\d+-\w+|target-[\w-]+|cia-controlword|opmode)$", pin):
                return "in"
            if _BUS_STATE.search(pin):
                return "out"
        if re.search(r"[.-]out$", pin):
            return "out"
        if re.search(r"[.-]in$", pin):
            return "in"
        return None

    def writer(self, signal):
        for pin in self.signals.get(signal, ()):
            if self.direction(pin) == "out":
                return pin
        return None

    def readers(self, signal, but=""):
        return [p for p in self.signals.get(signal, ()) if p != but and self.direction(p) != "out"]

    def float_setp(self, pin):
        try:
            value = float(self.setp[pin])
        except (KeyError, ValueError):
            return None
        return value if math.isfinite(value) else None

    def trace(self, pin, depth=0, seen=None):
        """The pins an input pin's value comes from, through logic."""
        signal = self.pin_signal.get(pin)
        if signal is None:
            return []
        source = self.writer(signal)
        if source is None:
            return []
        return [Leaf(lf.pin, lf.invert, lf.gain, [signal] + lf.path)
                for lf in self.trace_from(source, depth, seen)]

    def trace_from(self, source, depth=0, seen=None):
        """The pins an output pin's value comes from: itself, or the inputs
        of the logic it is the output of."""
        seen = set() if seen is None else seen
        if depth > MAX_DEPTH or source in seen:
            return []
        seen.add(source)
        inst = self.instance_of(source)
        spec = _PASS.get(self.instances.get(inst, ""))
        if not spec or source != f"{inst}.{spec[0]}":
            return [Leaf(source)]
        comp = self.instances[inst]
        flip = comp == "not"
        gain = 1.0
        inputs = list(spec[1])
        if comp == "xor2":
            # An xor2 with one input fixed is a switchable inverter.
            for k, name in enumerate(inputs):
                fixed = self.float_setp(f"{inst}.{name}")
                if fixed is not None and f"{inst}.{name}" not in self.pin_signal:
                    flip = bool(fixed)
                    inputs = [inputs[1 - k]]
                    break
        if comp == "scale":
            g = self.float_setp(f"{inst}.gain")
            gain = 1.0 if g is None else g
        out = []
        for name in inputs:
            for lf in self.trace(f"{inst}.{name}", depth + 1, seen):
                out.append(Leaf(lf.pin, lf.invert ^ flip, lf.gain * gain, [inst] + lf.path))
        return out


    def hardware(self, pin):
        """A pin of the machine's inputs / outputs: not LinuxCNC's own, not
        a bus state, not a component loaded in the HAL files."""
        return not (pin.startswith(_MACHINE_SIDE) or _BUS_STATE.search(pin) or self.instance_of(pin))


def _input_of(wiring, leaves):
    for lf in leaves:
        if wiring.hardware(lf.pin):
            return {"pin": lf.pin, "invert": lf.invert}
    return {"pin": "", "invert": False}


# -- the EtherCAT XML ---------------------------------------------------------------

def read_lcec_xml(path):
    """([drive dicts], [terminal dicts], {slave name -> position}) of an
    lcec configuration. Raises ValueError for a file that can't be read."""
    path = Path(path)
    try:
        if path.stat().st_size > hal_lcec.MAX_XML_BYTES:
            raise ValueError(f"{path.name} is too big")
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ValueError(f"can't read {path.name}: {exc.strerror or exc}") from None
    if "<!ENTITY" in text or "<!DOCTYPE" in text:
        raise ValueError(f"{path.name} declares entities; not read")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"{path.name}: {exc}") from None
    drives, terminals, names = [], [], {}
    masters = [root] if root.tag == "master" else root.findall("master")
    for master in masters[:1]:
        for pos, slave in enumerate(master.findall("slave")):
            idx = slave.get("idx", str(pos))
            slave_no = int(idx) if idx.isdigit() and int(idx) < 64 else pos
            if slave.get("name"):
                names[slave.get("name")] = slave_no
            kind = slave.get("type", "")
            if kind.lower() == "generic":
                drives.append({"slave": slave_no, "vid": slave.get("vid", "0x0"),
                               "pid": slave.get("pid", "0x0"), "name": slave.get("name", "")[:60]})
            elif re.match(r"^[A-Z]{2}[0-9]{4}(-[0-9]{4})?$", kind):
                terminals.append({"slave": slave_no, "type": kind})
    return drives, terminals, names


# -- scale -> counts and pitch ------------------------------------------------------------

def _round_count(value):
    n = round(value)
    if n < 1 or abs(value - n) > 1e-6 * max(1.0, value):
        return None
    if n & (n - 1) == 0 and n >= 256:
        return n
    if n % 1000 == 0 or n % 200 == 0:
        return n
    return None


def split_scale(scale_value):
    """(counts per turn, pitch, reverse) that give `scale_value` counts per
    unit with a common screw pitch and a round count; (|scale|, 1, ...)
    when none does. A guess: the wizard shows it for the user to correct."""
    reverse = scale_value < 0
    s = abs(scale_value)
    for pitch in _PITCHES:
        count = _round_count(s * pitch)
        if count is not None:
            return float(count), pitch, reverse
    return s, 1.0, reverse


# -- the ini ---------------------------------------------------------------------

def _get(ini, section, key, default=None):
    value = hal_graph.ini_value(ini, section, key)
    return default if value is None else value


def _float(ini, section, key, default):
    try:
        value = float(_get(ini, section, key, ""))
    except ValueError:
        return default
    return value if math.isfinite(value) else default


def _int(ini, section, key, default):
    try:
        return int(_get(ini, section, key, ""))
    except ValueError:
        return default


def guess_type(coords, ini, wiring):
    letters = "".join(dict.fromkeys(coords))
    if _get(ini, "DISPLAY", "LATHE", "0").strip() in ("1", "YES", "yes", "true") or letters == "XZ":
        return "lathe"
    if any(c.startswith("plasmac") for c in wiring.loaded) or "PLASMAC" in ini:
        return "plasma"
    if len(set(coords)) != len(coords):
        return "router_moving_gantry"
    return "mill"


def _connection_kind(wiring, files):
    loaded = wiring.loaded
    if "lcec" in loaded or "lcec_conf" in loaded:
        return "ethercat"
    if any(c.startswith("hm2_") or c == "hostmot2" for c in loaded):
        return "mesa"
    if "hal_parport" in loaded or "parport" in loaded:
        return "parport"
    return "sim"


def _motor_link(wiring, joint, slaves):
    """(output, scale or None) of a joint: the drive or step generator its
    position command goes to."""
    signal = wiring.pin_signal.get(f"joint.{joint}.motor-pos-cmd")
    for reader in wiring.readers(signal, f"joint.{joint}.motor-pos-cmd") if signal else ():
        inst = wiring.instance_of(reader)
        if wiring.instances.get(inst) == "cia402" and reader == f"{inst}.pos-cmd":
            scale_value = wiring.float_setp(f"{inst}.pos-scale")
            target = wiring.pin_signal.get(f"{inst}.drv-target-position")
            for pin in wiring.signals.get(target, ()):
                m = _TARGET.match(pin)
                if m:
                    label = m.group(1)
                    slave = int(label) if label.isdigit() else slaves.get(label)
                    if slave is not None:
                        return slave, scale_value
            return int(inst.rsplit(".", 1)[1]) if inst.rsplit(".", 1)[-1].isdigit() else joint, scale_value
        m = _STEPGEN.match(reader)
        if m:
            base = reader[: -len("position-cmd")]
            return int(m.group(1)), wiring.float_setp(base + "position-scale")
    return joint, None


def _motor_from_scale(motor, scale_value):
    if scale_value is None or scale_value == 0:
        return
    counts, pitch, reverse = split_scale(scale_value)
    if counts > 1e9:
        return
    motor.update(counts_per_rev=counts, motor_teeth=1.0, screw_teeth=1.0, pitch=pitch, reverse=reverse)


def _switches(wiring, joint, motor):
    home = _input_of(wiring, wiring.trace(f"joint.{joint}.home-sw-in"))
    neg = _input_of(wiring, wiring.trace(f"joint.{joint}.neg-lim-sw-in"))
    pos = _input_of(wiring, wiring.trace(f"joint.{joint}.pos-lim-sw-in"))
    motor["home_input"] = home
    shared = home["pin"] and home["pin"] in (neg["pin"], pos["pin"])
    motor["limit"] = "home_limit" if shared else "home" if home["pin"] else "none"
    other = [x for x in (neg, pos) if x["pin"] and x["pin"] != home["pin"]]
    if other:
        motor["limit_input"] = other[0]
        if neg["pin"] and neg["pin"] == pos["pin"]:
            motor["limit_side"] = "both"
        else:
            motor["limit_side"] = "min" if other[0] is neg else "max"


def _outputs(wiring, joint_letters):
    """{role: [(pin, leaf)]} of the hardware outputs, by what drives them."""
    roles = {}
    for pin in list(wiring.pin_signal):
        if not wiring.hardware(pin) or wiring.direction(pin) != "in":
            continue
        for lf in wiring.trace(pin):
            role = None
            analog = bool(_ANALOG.search(pin))
            if lf.pin in ("spindle.0.forward", "spindle.0.on"):
                # An analog output's enable follows the spindle too; the
                # on / off output is the digital one.
                role = None if analog else "spindle_on"
            elif lf.pin in ("spindle.0.speed-out", "spindle.0.speed-out-abs"):
                role = "spindle_speed" if analog else None
            elif lf.pin == "iocontrol.0.coolant-mist":
                role = "mist"
            elif lf.pin == "iocontrol.0.coolant-flood":
                role = "flood"
            else:
                m = re.match(r"^joint\.(\d+)\.amp-enable-out$", lf.pin)
                if m and joint_letters.get(int(m.group(1))) == "Z" and \
                        any("brake" in step for step in [pin] + lf.path):
                    role = "z_brake"
            if role:
                roles.setdefault(role, []).append((pin, lf))
    return roles


def import_ini(ini_path):
    """ImportResult of the configuration at `ini_path`. Raises
    ImportError_ when the ini can't be read."""
    ini_path = Path(ini_path)
    try:
        if ini_path.stat().st_size > hal_graph.MAX_FILE_BYTES:
            raise ImportError_(f"{ini_path.name} is too big.")
        files, ini = hal_graph.machine_files(ini_path)
    except OSError as exc:
        raise ImportError_(f"Can't read {ini_path.name}: {exc.strerror or exc}") from None
    notes = []
    for f in files:
        if not f.readable:
            notes.append(f"{f.label}: {f.note}.")
    lcec_pins, drives, terminals, slaves = {}, [], [], {}
    wiring = HalWiring(files, ini)
    if wiring.lcec_xml:
        xml = Path(wiring.lcec_xml)
        xml = xml if xml.is_absolute() else ini_path.parent / xml
        try:
            lcec_pins = hal_lcec.lcec_pins(xml)
            drives, terminals, slaves = read_lcec_xml(xml)
        except ValueError as exc:
            notes.append(f"EtherCAT: {exc}.")
        wiring.lcec_pins = lcec_pins

    coords = re.sub(r"[^A-Za-z]", "", _get(ini, "TRAJ", "COORDINATES", "")).upper()
    kins = _get(ini, "KINS", "KINEMATICS", "")
    m = re.search(r"coordinates=([A-Za-z]+)", kins)
    if m:
        coords = m.group(1).upper()
    if not coords or any(c not in prof.LINEAR_LETTERS + prof.ROTARY_LETTERS for c in coords):
        raise ImportError_(f"{ini_path.name}: no axes ([TRAJ] COORDINATES).")
    if len(coords) > prof.MAX_JOINTS:
        raise ImportError_(f"{ini_path.name}: more than {prof.MAX_JOINTS} joints.")
    machine_type = guess_type(coords, ini, wiring)
    name = _get(ini, "EMC", "MACHINE", ini_path.stem)[: prof.MAX_NAME].strip() or ini_path.stem
    name = re.sub(r"[\x00-\x1f\x7f]", "", name) or "My machine"
    data = prof.defaults(machine_type, name)
    units = _get(ini, "TRAJ", "LINEAR_UNITS", "mm").lower()
    data["units"] = "inch" if units in ("inch", "imperial", "in") else "mm"

    joint_letters = dict(enumerate(coords))
    axes = []
    for letter in dict.fromkeys(coords):
        sec = f"AXIS_{letter}"
        joints_ = [j for j, c in enumerate(coords) if c == letter][: prof.MAX_MOTORS_PER_AXIS]
        low = _float(ini, sec, "MIN_LIMIT", -100.0)
        high = _float(ini, sec, "MAX_LIMIT", 100.0)
        axis = prof.default_axis(letter, low, high)
        axis["max_velocity"] = _float(ini, sec, "MAX_VELOCITY", axis["max_velocity"])
        axis["max_acceleration"] = _float(ini, sec, "MAX_ACCELERATION", axis["max_acceleration"])
        first = f"JOINT_{joints_[0]}"
        home = axis["home"]
        home["final_position"] = _float(ini, first, "HOME", home["final_position"])
        home["switch_position"] = _float(ini, first, "HOME_OFFSET", home["final_position"])
        home["search_velocity"] = _float(ini, first, "HOME_SEARCH_VEL", 0.0)
        home["latch_velocity"] = _float(ini, first, "HOME_LATCH_VEL", 0.0)
        home["sequence"] = max(-9, min(9, _int(ini, first, "HOME_SEQUENCE", 0)))
        if not low <= home["final_position"] <= high:
            notes.append(f"Axis {letter}: HOME {home['final_position']:g} is outside its travel; "
                         f"the wizard uses {min(max(home['final_position'], low), high):g}.")
            home["final_position"] = min(max(home["final_position"], low), high)
        motors = []
        for j in joints_:
            motor = prof.default_motor(j)
            output, scale_value = _motor_link(wiring, j, slaves)
            motor["output"] = max(0, min(63, output))
            scale_value = scale_value if scale_value is not None else \
                _float(ini, f"JOINT_{j}", "SCALE", None) or _float(ini, f"JOINT_{j}", "STEP_SCALE", None)
            _motor_from_scale(motor, scale_value)
            if scale_value is None:
                notes.append(f"Joint {j} ({letter}): no scale found; the default motor is used.")
            _switches(wiring, j, motor)
            motors.append(motor)
        axis["motors"] = motors
        axes.append(axis)
    data["axes"] = axes

    kind = _connection_kind(wiring, files)
    data["connection"] = {"kind": kind,
                          "cycle_ns": max(250000, min(10000000, _int(ini, "EMCMOT", "SERVO_PERIOD", 1000000))),
                          "drives": drives, "terminals": terminals}

    roles = _outputs(wiring, joint_letters)
    spindle = data["spindle"]
    on = roles.get("spindle_on", [])
    speed = roles.get("spindle_speed", [])
    spindle["on_output"] = on[0][0] if on else ""
    spindle["speed_output"] = speed[0][0] if speed else ""
    spindle["kind"] = ("pwm" if "pwm" in speed[0][0] else "analog") if speed else "onoff" if on else "none"
    max_rpm = _float(ini, "SPINDLE_0", "MAX_FORWARD_VELOCITY", 0.0)
    if not max_rpm and speed and speed[0][1].gain > 0:
        # An EtherCAT analog output takes 0..1 for its full range (its
        # scale pin, 1 by default); other drivers take volts.
        full = 1.0 if speed[0][0].startswith("lcec.") else spindle["max_volts"]
        max_rpm = round(full / speed[0][1].gain)
    if 0 < max_rpm <= 200000:
        spindle["max_rpm"] = float(max_rpm)
    elif max_rpm:
        notes.append(f"Spindle: a max speed of {max_rpm:g} rpm read from the HAL; not used.")
    data["coolant"] = {"mist_output": roles["mist"][0][0] if roles.get("mist") else "",
                       "flood_output": roles["flood"][0][0] if roles.get("flood") else ""}

    estop = wiring.trace("iocontrol.0.emc-enable-in")
    data["safety"] = {"estop_input": _input_of(wiring, estop),
                      "bus_check": any(_BUS_STATE.search(lf.pin) for lf in estop) or kind != "ethercat",
                      "z_brake_output": roles["z_brake"][0][0] if roles.get("z_brake") else ""}
    if kind == "ethercat" and not any(_BUS_STATE.search(lf.pin) for lf in estop):
        data["safety"]["bus_check"] = False

    data["probe"] = _probes(wiring, ini, notes)
    if kind == "sim":
        # A simulator has no drives: no scale to read is no news.
        notes = [n for n in notes if "no scale found" not in n]

    base = _saved_profile(ini_path, notes)
    if base is not None:
        data = _overlay(base, data)
    try:
        return ImportResult(prof.clean(data), notes)
    except prof.ProfileError as exc:
        raise ImportError_(f"{ini_path.name}: {exc}") from None


def _probes(wiring, ini, notes):
    out = {"probe_input": {"pin": "", "invert": False}, "tls_input": {"pin": "", "invert": False}}
    # The controller's own ini keys name the pins of each one.
    for key, role in (("PROBE_PIN", "probe_input"), ("TLS_PIN", "tls_input")):
        pin = _get(ini, "DISPLAY", key, "")
        if pin and (wiring.instance_of(pin) or pin in wiring.pin_signal):
            out[role] = _input_of(wiring, wiring.trace_from(pin))
    leaves = [lf for lf in wiring.trace("motion.probe-input") if wiring.hardware(lf.pin)]
    known = {out["probe_input"]["pin"], out["tls_input"]["pin"]}
    rest = [lf for lf in leaves if lf.pin not in known]
    for role in ("probe_input", "tls_input"):
        if not out[role]["pin"] and rest:
            lf = rest.pop(0)
            out[role] = {"pin": lf.pin, "invert": lf.invert}
            if role == "tls_input":
                notes.append("Two probe inputs: the second is taken as the tool setter (TLS_PIN names it).")
    return out


def _saved_profile(ini_path, notes):
    path = ini_path.parent / PROFILE_FILE
    try:
        if not path.is_file():
            return None
        if path.stat().st_size > MAX_PROFILE_BYTES:
            notes.append(f"{PROFILE_FILE} is too big; not read.")
            return None
        return prof.clean(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        notes.append(f"{PROFILE_FILE} not read: {exc}")
        return None


def _overlay(base, read):
    """The saved profile with what the ini and HAL say laid over it: the
    ini wins, the profile keeps what an ini can't say (pitch, pulleys)."""
    out = prof.copy_of(read)
    out["type"] = base["type"] if base["type"] != "mill" or read["type"] == "mill" else read["type"]
    by_letter = {a["letter"]: a for a in base["axes"]}
    for axis in out["axes"]:
        old = by_letter.get(axis["letter"])
        if not old or len(old["motors"]) != len(axis["motors"]):
            continue
        for motor, old_motor in zip(axis["motors"], old["motors"]):
            try:
                same = math.isclose(prof.scale(motor), prof.scale(old_motor), rel_tol=1e-9)
            except ValueError:
                same = False
            if same:
                for key in ("counts_per_rev", "motor_teeth", "screw_teeth", "pitch", "reverse"):
                    motor[key] = old_motor[key]
    out["spindle"]["max_volts"] = base["spindle"]["max_volts"]
    return out

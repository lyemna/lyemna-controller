# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""HAL wiring for the XHC WHB04B-6 pendant, done at run time with halcmd so
the controller's own HAL files and code stay untouched.

The connections follow the xhc_whb04b_6.hal example that ships with
LinuxCNC, adapted to a machine whose HAL may already use the same pins
(here: the ESP32 pendant, pendant.hal, which drives the axis jog pins and
halui's commands):

- STATUS pins (a LinuxCNC output -> a pendant input, e.g. machine is-on,
  positions): the pendant pin joins the signal the output is already on,
  or a new whb-* signal. Nothing else changes.
- COMMAND pins (a pendant output -> a LinuxCNC input, e.g. jog counts,
  program run): an input pin has one writer only. With `take_over`, the
  input's current signal (or set value) is remembered, the pin is moved to
  a whb-* signal, and restore() gives it back exactly. Without, a command
  whose input is in use is skipped and listed.

halcmd is slow to start on the Pi (tens of ms a call), so the pins are read
with one call, every connection is made by one halcmd script, and the
result is read back to keep only what really linked.

No Qt here: tests drive it with a fake halcmd.
"""

import os
import re
import subprocess
import tempfile

DRIVER = "xhc-whb04b-6"          # the userspace component LinuxCNC ships
DRIVER_ARGS = ("-HsfB",)          # as in the LinuxCNC example: halui mode, start/stop, feed knob
SIGNAL_PREFIX = "whb-"
_HALCMD_TIMEOUT_S = 10
# Pin, signal and component names, and values as halcmd prints them (1e+05).
_NAME = re.compile(r"^[A-Za-z0-9_.+\-]+$")


class HalError(RuntimeError):
    pass


def _check(args):
    for arg in args:
        if not _NAME.match(str(arg)):
            raise HalError(f"refused halcmd argument {arg!r}")


class HalCmd:
    """halcmd, never through a shell."""

    def __init__(self, program="halcmd"):
        self.program = program

    def _run(self, argv):
        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=_HALCMD_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HalError(f"{' '.join(argv[1:])}: {exc}") from None
        return done

    def __call__(self, *args):
        """One command; its output, or HalError."""
        _check(args)
        done = self._run([self.program, "-s", *map(str, args)])
        if done.returncode != 0:
            raise HalError((done.stderr or done.stdout).strip() or f"halcmd {args[0]} failed")
        return done.stdout

    def start(self, *args):
        """A loadusr: the started program keeps running and holds any pipe
        it inherits, so its output is not captured - only halcmd's exit
        status counts."""
        _check(args)
        try:
            done = subprocess.run(
                [self.program, *map(str, args)], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=_HALCMD_TIMEOUT_S,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HalError(f"{' '.join(map(str, args))}: {exc}") from None
        if done.returncode != 0:
            raise HalError(f"halcmd {' '.join(map(str, args))} failed ({done.returncode})")

    def script(self, commands):
        """Many commands in one halcmd, going on past errors (-k); the
        error text (empty when all went well)."""
        if not commands:
            return ""
        for command in commands:
            _check(command)
        fd, path = tempfile.mkstemp(prefix="whb-", suffix=".hal")
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write("\n".join(" ".join(map(str, c)) for c in commands) + "\n")
            done = self._run([self.program, "-k", "-s", "-f", path])
        finally:
            os.unlink(path)
        return done.stderr.strip() if done.returncode != 0 or done.stderr.strip() else ""


def parse_pins(text):
    """{name: (type, direction, value, signal or None)} from
    `halcmd -s show pin`. A line is
    "<owner> <type> <dir> <value> <name> [<==|==>|<=> <signal>]"."""
    pins = {}
    for line in text.splitlines():
        parts = line.split()
        for i, part in enumerate(parts):
            if part in ("IN", "OUT", "I/O") and i >= 2 and len(parts) > i + 2:
                name = parts[i + 2]
                signal = parts[i + 4] if len(parts) > i + 4 and parts[i + 3] in ("<==", "==>", "<=>") else None
                pins[name] = (parts[i - 1], part, parts[i + 1], signal)
                break
    return pins


def homed_joints(kinematics):
    """{axis letter: first joint} from the ini's [KINS]KINEMATICS, e.g.
    "trivkins coordinates=XYYZ" -> X 0, Y 1, Z 3 (a gantry: Z is joint 3).
    Without coordinates, X Y Z are joints 0 1 2."""
    match = re.search(r"coordinates=([A-Za-z]+)", kinematics or "")
    letters = (match.group(1) if match else "XYZ").upper()
    joints = {}
    for index, letter in enumerate(letters):
        joints.setdefault(letter, index)
    return joints


def status_links(joints):
    """(LinuxCNC output pin, pendant input pin)."""
    links = [
        ("halui.machine.is-on", "whb.halui.machine.is-on"),
        ("halui.program.is-idle", "whb.halui.program.is-idle"),
        ("halui.program.is-paused", "whb.halui.program.is-paused"),
        ("halui.program.is-running", "whb.halui.program.is-running"),
        ("halui.flood.is-on", "whb.halui.flood.is-on"),
        ("halui.mist.is-on", "whb.halui.mist.is-on"),
        ("halui.spindle.0.override.value", "whb.halui.spindle-override.value"),
        ("halui.feed-override.value", "whb.halui.feed-override.value"),
        ("halui.max-velocity.value", "whb.halui.max-velocity.value"),
    ]
    for mode in ("auto", "manual", "mdi", "joint", "teleop"):
        links.append((f"halui.mode.is-{mode}", f"whb.halui.mode.is-{mode}"))
    for axis in "xyz":
        links.append((f"halui.axis.{axis}.pos-feedback", f"whb.halui.axis.{axis}.pos-feedback"))
        links.append((f"halui.axis.{axis}.pos-relative", f"whb.halui.axis.{axis}.pos-relative"))
        joint = joints.get(axis.upper())
        if joint is not None:
            links.append((f"halui.joint.{joint}.is-homed", f"whb.halui.joint.{axis}.is-homed"))
    return links


def command_links():
    """(pendant output pin, LinuxCNC input pin)."""
    # No whb.halui.machine.on/off: the driver toggles those with the RESET
    # key, which the plugin makes the E-stop instead (plugin.py, ESTOP_BUTTON).
    links = [
        ("whb.halui.flood.on", "halui.flood.on"),
        ("whb.halui.flood.off", "halui.flood.off"),
        ("whb.halui.mist.on", "halui.mist.on"),
        ("whb.halui.mist.off", "halui.mist.off"),
        ("whb.button.m-home", "halui.home-all"),
        ("whb.halui.spindle-override.scale", "halui.spindle.0.override.scale"),
        ("whb.halui.spindle-override.increase", "halui.spindle.0.override.increase"),
        ("whb.halui.spindle-override.decrease", "halui.spindle.0.override.decrease"),
        ("whb.halui.feed-override.scale", "halui.feed-override.scale"),
        ("whb.halui.feed-override.increase", "halui.feed-override.increase"),
        ("whb.halui.feed-override.decrease", "halui.feed-override.decrease"),
    ]
    for action in ("run", "pause", "resume", "stop"):
        links.append((f"whb.halui.program.{action}", f"halui.program.{action}"))
    for mode in ("auto", "manual", "mdi", "joint", "teleop"):
        links.append((f"whb.halui.mode.{mode}", f"halui.mode.{mode}"))
    for axis in "xyz":
        for pin in ("jog-scale", "jog-counts", "jog-enable", "jog-vel-mode"):
            links.append((f"whb.axis.{axis}.{pin}", f"axis.{axis}.{pin}"))
    return links


def _signal_for(pin):
    name = pin[len("whb."):] if pin.startswith("whb.") else pin
    return SIGNAL_PREFIX + name.replace(".", "-")


class Linker:
    """Makes the pendant's connections and undoes exactly what it made."""

    def __init__(self, halcmd, joints, take_over=True):
        self.hal = halcmd
        self.joints = joints
        self.take_over = take_over
        self.loaded_driver = False
        self.linked = []        # status: (pendant pin, signal, created)
        self.taken = []         # commands: (input pin, whb signal, previous signal, previous value)
        self.skipped = []       # (pin, why)

    def pins(self):
        return parse_pins(self.hal("show", "pin"))

    # -- the driver ---------------------------------------------------------

    def driver_running(self):
        return DRIVER in self.hal("show", "comp", DRIVER).split()

    def start_driver(self):
        """Load the pendant's driver unless something already did."""
        if not self.driver_running():
            self.hal.start("loadusr", "-W", DRIVER, *DRIVER_ARGS)
            self.loaded_driver = True

    # -- connecting ---------------------------------------------------------

    def connect(self, own_component=None, buttons=()):
        """Every status and command link (and the buttons to the plugin's
        own component, with halui's program-is-idle and the pendant's
        is-connected). Returns the halcmd
        errors; what didn't link is in `skipped`."""
        pins = self.pins()
        commands, links, takes = [], [], []
        self._new_signals = {}   # output pin -> the signal this plan puts it on
        status = list(status_links(self.joints))
        if own_component:
            status += [(f"whb.button.{b}", f"{own_component}.{b}") for b in buttons]
            status.append(("halui.program.is-idle", f"{own_component}.program-is-idle"))
            status.append(("whb.pendant.is-connected", f"{own_component}.pendant-connected"))
        for source, pendant_pin in status:
            self._plan_status(pins, source, pendant_pin, commands, links)
        for pendant_pin, target in command_links():
            self._plan_command(pins, pendant_pin, target, commands, takes)
        errors = self.hal.script(commands)

        # Keep only what really linked, so restore() undoes no more.
        after = self.pins()
        for pendant_pin, signal, created in links:
            if after.get(pendant_pin, (None,) * 4)[3] == signal:
                self.linked.append((pendant_pin, signal, created))
            else:
                self.skipped.append((pendant_pin, "did not link"))
        for target, signal, previous_signal, previous_value in takes:
            if after.get(target, (None,) * 4)[3] == signal:
                self.taken.append((target, signal, previous_signal, previous_value))
                continue
            self.skipped.append((target, "did not link"))
            if previous_signal is not None and after.get(target, (None,) * 4)[3] is None:
                self.hal.script([("linksp", previous_signal, target)])  # leave it as found
        return errors

    def _plan_status(self, pins, source, pendant_pin, commands, links):
        src, dst = pins.get(source), pins.get(pendant_pin)
        if src is None or dst is None:
            self.skipped.append((pendant_pin, f"{source if src is None else pendant_pin} not found"))
            return
        if dst[3] is not None:
            return  # already connected (a HAL file)
        existing = src[3] or self._new_signals.get(source)
        if existing is not None:
            # Already on a signal (a HAL file's, or one this plan makes for
            # another reader, e.g. program-is-idle): join it.
            commands.append(("linksp", existing, pendant_pin))
            links.append((pendant_pin, existing, False))
        else:
            signal = _signal_for(pendant_pin)
            commands.append(("net", signal, source, pendant_pin))
            links.append((pendant_pin, signal, True))
            self._new_signals[source] = signal

    def _plan_command(self, pins, pendant_pin, target, commands, takes):
        src, dst = pins.get(pendant_pin), pins.get(target)
        if src is None or dst is None:
            self.skipped.append((target, f"{pendant_pin if src is None else target} not found"))
            return
        if src[3] is not None:
            return  # already connected (a HAL file)
        previous_signal, previous_value = dst[3], dst[2]
        if previous_signal is not None:
            if not self.take_over:
                self.skipped.append((target, f"in use by {previous_signal}"))
                return
            commands.append(("unlinkp", target))
        signal = _signal_for(target)
        commands.append(("net", signal, pendant_pin, target))
        takes.append((target, signal, previous_signal, previous_value))

    # -- undoing ------------------------------------------------------------

    def restore(self):
        """Give every taken input back (its signal, or its value), remove
        the whb-* signals and unload the driver if this plugin loaded it -
        one halcmd script that keeps going past errors. Returns them."""
        commands = []
        for target, signal, previous_signal, previous_value in reversed(self.taken):
            commands.append(("unlinkp", target))
            commands.append(("delsig", signal))
            if previous_signal is not None:
                commands.append(("linksp", previous_signal, target))
            elif previous_value is not None:
                commands.append(("setp", target, previous_value))
        for pendant_pin, signal, created in reversed(self.linked):
            commands.append(("delsig", signal) if created else ("unlinkp", pendant_pin))
        if self.loaded_driver:
            commands.append(("unload", DRIVER))
        self.taken, self.linked, self.loaded_driver = [], [], False
        try:
            return self.hal.script(commands)
        except HalError as exc:
            return str(exc)

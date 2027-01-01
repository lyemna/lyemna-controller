# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the XHC WHB04B-6 pendant plugin (examples/plugins/xhc_whb04b_6),
with a fake halcmd (run: python -m unittest discover tests)."""

import importlib.util
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cnc_ui.plugins import installer  # noqa: E402
from cnc_ui.plugins.manifest import parse_manifest  # noqa: E402

FOLDER = Path(__file__).resolve().parent.parent / "examples" / "plugins" / "xhc_whb04b_6"
_spec = importlib.util.spec_from_file_location("xhc_hal_link", FOLDER / "hal_link.py")
hl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hl)


class FakeHal:
    """A HAL pin table driven like halcmd: pins {name: [type, dir, value,
    signal]}, signals {name: set of pins}."""

    def __init__(self, pins):
        self.pins = {n: list(v) for n, v in pins.items()}
        self.loaded = set()
        self.started = []

    def _show(self):
        return "\n".join(f"comp {t} {d} {v} {n}" + (f" <== {s}" if s else "")
                         for n, (t, d, v, s) in self.pins.items())

    def __call__(self, *args):
        if args[:2] == ("show", "pin"):
            return self._show()
        if args[:2] == ("show", "comp"):
            return " ".join(self.loaded)
        if args[:2] == ("show", "sig"):
            return " ".join(sorted({p[3] for p in self.pins.values() if p[3]}))
        raise AssertionError(args)

    def start(self, *args):
        self.started.append(args)
        self.loaded.add(hl.DRIVER)

    def script(self, commands):
        errors = []
        for command in commands:
            op, rest = command[0], command[1:]
            try:
                getattr(self, "_" + op)(*rest)
            except ValueError as exc:
                errors.append(str(exc))
        return "\n".join(errors)

    def _link(self, pin, signal):
        if self.pins[pin][3] not in (None, signal):
            raise ValueError(f"{pin} already linked to {self.pins[pin][3]}")
        self.pins[pin][3] = signal

    def _net(self, signal, *pins):
        if any(p[3] == signal for p in self.pins.values()):
            raise ValueError(f"signal {signal} exists")
        for pin in pins:
            self._link(pin, signal)

    def _linksp(self, signal, pin):
        self._link(pin, signal)

    def _unlinkp(self, pin):
        self.pins[pin][3] = None

    def _delsig(self, signal):
        for p in self.pins.values():
            if p[3] == signal:
                p[3] = None

    def _setp(self, pin, value):
        self.pins[pin][2] = value

    def _unload(self, name):
        self.loaded.discard(name)


def machine_pins():
    """A LinuxCNC + ESP32 pendant HAL like this machine's, plus every pin
    the XHC driver makes."""
    pins = {}
    for _src, pendant_pin in hl.status_links(hl.homed_joints("trivkins coordinates=XYYZ")):
        pins[pendant_pin] = ("bit", "IN", "FALSE", None)
        pins[_src] = ("bit", "OUT", "FALSE", None)
    for pendant_pin, target in hl.command_links():
        pins[pendant_pin] = ("bit", "OUT", "FALSE", None)
        pins[target] = ("bit", "IN", "FALSE", None)
    # The ESP32 pendant's wiring (pendant.hal).
    pins["axis.x.jog-counts"] = ("s32", "IN", "0", "mpg-counts")
    pins["halui.machine.on"] = ("bit", "IN", "FALSE", "pendant-power-on")
    pins["halui.machine.is-on"] = ("bit", "OUT", "FALSE", "pendant-on")
    pins["halui.feed-override.scale"] = ("float", "IN", "0.01", None)
    for name in ("safe-z", "program-is-idle", "pendant-connected"):
        pins[f"lyemna-xhc.{name}"] = ("bit", "IN", "FALSE", None)
    pins["whb.button.safe-z"] = ("bit", "OUT", "FALSE", None)
    pins["whb.pendant.is-connected"] = ("bit", "OUT", "FALSE", None)
    return pins


class LinkerTest(unittest.TestCase):
    def connect(self, take_over=True):
        self.hal = FakeHal(machine_pins())
        self.before = {n: list(v) for n, v in self.hal.pins.items()}
        linker = hl.Linker(self.hal, hl.homed_joints("trivkins coordinates=XYYZ"), take_over)
        linker.start_driver()
        self.assertEqual(linker.connect("lyemna-xhc", ["safe-z"]), "")
        return linker

    def test_take_over_and_give_back(self):
        linker = self.connect()
        pins = self.hal.pins
        self.assertEqual(pins["axis.x.jog-counts"][3], "whb-axis-x-jog-counts")   # taken from mpg-counts
        # RESET is the E-stop now (plugin.py): machine on stays the ESP32's.
        self.assertEqual(pins["halui.machine.on"][3], "pendant-power-on")
        self.assertEqual(pins["whb.halui.machine.is-on"][3], "pendant-on")         # joins the ESP32's signal
        self.assertEqual(pins["whb.halui.joint.z.is-homed"][3], pins["halui.joint.3.is-homed"][3])  # gantry: Z = joint 3
        # program-is-idle feeds the pendant and the plugin: one signal.
        self.assertEqual(pins["lyemna-xhc.program-is-idle"][3], pins["whb.halui.program.is-idle"][3])
        self.assertEqual(linker.skipped, [])

        self.assertEqual(linker.restore(), "")
        self.assertEqual({n: v for n, v in self.hal.pins.items()}, self.before)
        self.assertNotIn(hl.DRIVER, self.hal.loaded)

    def test_without_take_over(self):
        linker = self.connect(take_over=False)
        self.assertEqual(self.hal.pins["axis.x.jog-counts"][3], "mpg-counts")       # left alone
        self.assertIn(("axis.x.jog-counts", "in use by mpg-counts"), linker.skipped)
        linker.restore()
        self.assertEqual(self.hal.pins, self.before)

    def test_driver_already_running_is_kept(self):
        hal = FakeHal(machine_pins())
        hal.loaded.add(hl.DRIVER)
        linker = hl.Linker(hal, {}, True)
        linker.start_driver()
        self.assertEqual(hal.started, [])
        linker.restore()
        self.assertIn(hl.DRIVER, hal.loaded)

    def test_parse_and_arguments(self):
        line = "xhc-whb04b-6 bit   IN FALSE whb.halui.machine.is-on <== mysig\nhalui float IN 0.01 halui.x"
        self.assertEqual(hl.parse_pins(line), {
            "whb.halui.machine.is-on": ("bit", "IN", "FALSE", "mysig"),
            "halui.x": ("float", "IN", "0.01", None),
        })
        self.assertEqual(hl.homed_joints("trivkins coordinates=XYYZ kinstype=BOTH"), {"X": 0, "Y": 1, "Z": 3})
        with self.assertRaises(hl.HalError):
            hl.HalCmd()("net", "a;rm -rf", "b")


def _load_plugin_module():
    """plugin.py as the plugin manager loads it: a package, for its
    relative import of hal_link."""
    import importlib
    import types
    package = types.ModuleType("xhc_test_pkg")
    package.__path__ = [str(FOLDER)]
    sys.modules["xhc_test_pkg"] = package
    return importlib.import_module("xhc_test_pkg.plugin")


class _Machine:
    def __init__(self):
        self.calls = []

    def estop(self):
        self.calls.append("estop")

    def mdi(self, line):
        self.calls.append(("mdi", line))


class EstopButtonTest(unittest.TestCase):
    def setUp(self):
        module = _load_plugin_module()
        self.module = module
        plugin = module.XhcPendantPlugin.__new__(module.XhcPendantPlugin)
        self.machine = _Machine()
        self.problems = []
        plugin.context = type("Context", (), {
            "machine": self.machine, "report_problem": self.problems.append})()
        plugin._commands = {button: "" for button in module.BUTTONS}
        plugin._commands["safe-z"] = "G53 G0 Z0"
        plugin._previous = {}
        plugin._state = {"pendant": True}
        plugin._refresh_page = lambda: None
        self.pins = {name: False for name in (*module.BUTTONS, module.ESTOP_BUTTON)}
        self.pins.update({"program-is-idle": True, "pendant-connected": True})
        plugin._component = self.pins
        self.plugin = plugin

    def press(self, button, idle=True):
        self.pins["program-is-idle"] = idle
        self.pins[button] = True
        self.plugin._poll_buttons()
        self.plugin._poll_buttons()   # held: no second action
        self.pins[button] = False
        self.plugin._poll_buttons()

    def test_reset_trips_the_estop_even_while_a_program_runs(self):
        self.press(self.module.ESTOP_BUTTON, idle=False)
        self.assertEqual(self.machine.calls, ["estop"])
        self.press(self.module.ESTOP_BUTTON)
        self.assertEqual(self.machine.calls, ["estop", "estop"])
        self.assertEqual(self.problems, [])

    def test_other_buttons_still_run_their_mdi(self):
        self.press("safe-z")
        self.assertEqual(self.machine.calls, [("mdi", "G53 G0 Z0")])

    def test_missing_permission_is_reported(self):
        def refuse():
            raise PermissionError("needs estop")
        self.machine.estop = refuse
        self.press(self.module.ESTOP_BUTTON)
        self.assertIn("did not trip the E-stop", self.problems[0])

    def test_reset_is_not_wired_to_machine_on_off(self):
        targets = {target for _pin, target in hl.command_links()}
        self.assertFalse(targets & {"halui.machine.on", "halui.machine.off"})


class PackageTest(unittest.TestCase):
    def test_manifest_and_install(self):
        manifest = parse_manifest((FOLDER / "plugin.json").read_bytes())
        self.assertEqual(manifest.permissions, ("mdi", "estop"))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for path in FOLDER.iterdir():
                if path.is_file() and path.suffix in (".py", ".json", ".svg", ".md"):
                    archive.writestr(f"xhc_whb04b_6/{path.name}", path.read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            installed = installer.install_bytes(Path(tmp), buffer.getvalue())
            self.assertEqual(installed.id, "xhc_whb04b_6")


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ESP32 test I/O: the line protocol, the HAL component's logic without a
board or LinuxCNC, the firmware's pin map, and what the HAL section knows
of its pins (run: python -m unittest tests.test_esp32_io)."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import esp32_io  # noqa: E402
from cnc_ui import esp32_io_protocol as proto  # noqa: E402
from cnc_ui import hal_catalog, hal_graph  # noqa: E402
from cnc_ui.hal_graph import HalFile, build_graph  # noqa: E402

PINS_H = ROOT / "firmware" / "esp32_io" / "src" / "pins.h"
C = proto.Counts()


def _state(inputs="0", touches="0", boot="0", adcs=("0",) * proto.DEFAULT_ADCS):
    return f"S {inputs} {touches} {boot} {' '.join(adcs)}\n".encode()


class ProtocolTest(unittest.TestCase):
    def test_hello(self):
        hello = proto.parse_line(b"H esp32_io 1 10 8 4 2\n", C)
        self.assertEqual(hello, proto.Hello(1, proto.Counts(10, 8, 4, 2)))
        self.assertIsNone(proto.check_hello(hello, C))
        self.assertIn("protocol 2", proto.check_hello(proto.Hello(2, C), C))
        self.assertIn("started with", proto.check_hello(proto.Hello(1, proto.Counts(9, 8, 4, 2)), C))

    def test_state(self):
        state = proto.parse_line(_state("201", "2", "1", ("0", "4095", "2048", "17")), C)
        self.assertEqual(state.inputs[0], True)
        self.assertEqual(state.inputs[9], True)
        self.assertEqual(sum(state.inputs), 2)
        self.assertEqual(state.touches, (False, True))
        self.assertTrue(state.boot)
        self.assertEqual(state.adcs[1], 1.0)
        self.assertAlmostEqual(state.adcs[2], 0.5, places=3)

    def test_bad_lines_are_refused(self):
        for bad in (
            b"", b"\n", b"X 1 2\n", b"H esp32_io 1 10 8 4\n", b"H other 1 10 8 4 2\n",
            b"H esp32_io 1 99 8 4 2\n",                       # more inputs than a mask holds
            _state("400"),                                    # input 10 of a 10-input board
            _state(touches="4"), _state(boot="2"), _state("zz"), _state("-1"),
            _state(adcs=("0", "0", "0", "4096")),             # above 12 bits
            _state(adcs=("0", "0", "0")),                     # one ADC missing
            _state(adcs=("0", "0", "0", "1.5")),
            b"S 0 0 0 0 0 0 \xe9\n",                          # not ASCII
            b"S " + b"0" * 200 + b"\n",
        ):
            with self.subTest(bad=bad[:40]), self.assertRaises(proto.ProtocolError):
                proto.parse_line(bad, C)

    def test_outputs_line(self):
        self.assertEqual(proto.outputs_line([True, False, True]), b"O 5 0\n")
        self.assertEqual(proto.outputs_line([False] * 8, red=True, blue=True), b"O 0 5\n")
        self.assertEqual(proto.outputs_line([True] * 32), b"O ffffffff 0\n")

    def test_names_and_ports(self):
        for good in ("esp1", "esp2", "esp42"):
            self.assertEqual(proto.check_name(good), good)
        for bad in ("esp", "pendant", "esp1.x", "ESP1", "esp123", "", None):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                proto.check_name(bad)
        for good in ("/dev/ttyACM0", "/dev/ttyUSB12", "COM3",
                     "/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_F4:12:FA:00:11:22-if00"):
            self.assertEqual(proto.check_port(good), good)
        for bad in ("/dev/sda", "/dev/ttyACM0; rm -rf /", "/dev/serial/by-id/../../sda", "ttyACM0", "/etc/passwd"):
            with self.subTest(port=bad), self.assertRaises(ValueError):
                proto.check_port(bad)

    def test_counts_are_bounded(self):
        for bad in (proto.Counts(33, 8, 4, 2), proto.Counts(10, -1, 4, 2), proto.Counts(10, 8, 9, 2),
                    proto.Counts(True, 8, 4, 2)):
            with self.subTest(counts=bad), self.assertRaises(ValueError):
                bad.check()


class ComponentTest(unittest.TestCase):
    """esp32_io.py's Board and pin logic, without pyserial or hal."""

    def setUp(self):
        self.logged = []
        self.board = esp32_io.Board(C, self.logged.append)

    def test_needs_a_matching_hello_first(self):
        self.board.feed(_state("1"), 0.0)
        self.assertFalse(self.board.connected(0.0))           # no H line yet: ignored
        self.board.feed(b"H esp32_io 1 9 8 4 2\n", 0.0)
        self.board.feed(_state("1"), 0.0)
        self.assertFalse(self.board.connected(0.0))           # wrong counts
        self.assertTrue(any("started with" in m for m in self.logged))
        self.board.feed(b"H esp32_io 1 10 8 4 2\n", 0.0)
        self.board.feed(_state("1"), 0.0)
        self.assertTrue(self.board.connected(0.1))
        self.assertTrue(self.board.state.inputs[0])

    def test_stale_and_bad_lines(self):
        self.board.feed(b"H esp32_io 1 10 8 4 2\n", 0.0)
        self.board.feed(_state(), 1.0)
        self.assertTrue(self.board.connected(1.2))
        self.assertFalse(self.board.connected(1.0 + esp32_io.STALE_S + 0.01))
        self.board.feed(b"S nonsense\n", 1.0)
        self.assertEqual(self.board.errors, 1)

    def test_inputs_read_0_without_a_board(self):
        comp = {}
        esp32_io._apply(comp, C, None)
        self.assertTrue(all(v in (False, 0.0) for v in comp.values()))
        self.assertFalse(comp["in-00-not"])                    # not "open" either: unknown
        state = proto.parse_line(_state("1", "1", "0", ("4095", "0", "0", "0")), C)
        esp32_io._apply(comp, C, state)
        self.assertEqual((comp["in-00"], comp["in-00-not"], comp["in-01-not"]), (True, False, True))
        self.assertEqual((comp["touch-0"], comp["adc-0"]), (True, 1.0))

    def test_too_long_lines_are_dropped(self):
        class FakeSerial:
            def __init__(self, data):
                self.data = data

            @property
            def in_waiting(self):
                return len(self.data)

            def read(self, n):
                out, self.data = self.data[:n], self.data[n:]
                return out

        link = esp32_io.Link("/dev/ttyACM0", self.logged.append)
        link._serial = FakeSerial(b"x" * 300)
        lines = link.lines()
        self.assertEqual(len(lines), 1)
        with self.assertRaises(proto.ProtocolError):
            proto.parse_line(lines[0], C)
        link._serial = FakeSerial(b"H esp32_io 1 10 8 4 2\nS 0")
        self.assertEqual(link.lines(), [b"H esp32_io 1 10 8 4 2"])   # the half line waits

    def test_arguments_are_checked(self):
        args = esp32_io.parse_args(["--port", "/dev/ttyACM0", "--name", "esp2", "--inputs", "4"])
        self.assertEqual((args.name, args.counts.inputs), ("esp2", 4))
        for bad in (["--port", "/dev/sda"], ["--port", "/dev/ttyACM0", "--name", "x"],
                    ["--port", "/dev/ttyACM0", "--outputs", "40"]):
            with self.subTest(args=bad), self.assertRaises(SystemExit):
                esp32_io.parse_args(bad)


class FirmwareTest(unittest.TestCase):
    """firmware/esp32_io/src/pins.h matches the defaults and avoids the
    YD-ESP32-S3's own pins."""

    @classmethod
    def setUpClass(cls):
        text = PINS_H.read_text(encoding="utf-8")
        cls.lists = {name: [int(p) for p in re.findall(r"\d+", body)]
                     for name, body in re.findall(r"(\w+_PINS)\[\] = \{([^}]*)\}", text)}

    def test_counts_match_the_defaults(self):
        self.assertEqual(len(self.lists["INPUT_PINS"]), proto.DEFAULT_INPUTS)
        self.assertEqual(len(self.lists["OUTPUT_PINS"]), proto.DEFAULT_OUTPUTS)
        self.assertEqual(len(self.lists["ADC_PINS"]), proto.DEFAULT_ADCS)
        self.assertEqual(len(self.lists["TOUCH_PINS"]), proto.DEFAULT_TOUCHES)

    def test_safe_pins_used_once(self):
        used = [p for pins in self.lists.values() for p in pins]
        self.assertEqual(len(used), len(set(used)))
        reserved = {0, 3, 45, 46, 19, 20, 35, 36, 37, 43, 44, 48} | set(range(22, 35))
        self.assertFalse(set(used) & reserved)
        self.assertTrue(all(1 <= p <= 10 for p in self.lists["ADC_PINS"]))     # ADC1
        self.assertTrue(all(1 <= p <= 14 for p in self.lists["TOUCH_PINS"]))   # touch-capable


class HalSectionTest(unittest.TestCase):
    def test_catalog_knows_every_pin(self):
        for name, spec in proto.pin_names("esp2", C).items():
            self.assertEqual(hal_catalog.system_pin(name), spec, name)

    def test_hal_file_declares_all_pins(self):
        text = (ROOT / "esp32_io.hal").read_text(encoding="utf-8")
        g = build_graph([HalFile(str(ROOT / "esp32_io.hal"), "esp32_io.hal", "postgui", text.splitlines())])
        self.assertEqual(g.declared["esp1.in-09"], ("bit", "out"))
        self.assertEqual(g.declared["esp1.out-07"], ("bit", "in"))
        self.assertNotIn("esp1.in-10", g.declared)
        self.assertEqual(hal_graph.node_family(g.nodes["esp1"]), ("esp32", "ESP32 test I/O"))
        self.assertFalse([p for p in g.problems if p.severity == "error"])

    def test_loadusr_line(self):
        words = "loadusr -Wn esp3 python3 esp32_io.py --name esp3 --port /dev/ttyACM1 --inputs 2".split()
        pins = proto.loadusr_pins(words)
        self.assertIn("esp3.in-01", pins)
        self.assertNotIn("esp3.in-02", pins)
        self.assertEqual(proto.loadusr_name(words), "esp3")
        self.assertEqual(proto.loadusr_name("loadusr python3 esp32_io.py --port /dev/ttyACM0".split()), "esp1")
        self.assertEqual(hal_graph.pin_module("esp3.in-00", {}), "esp3")
        with self.assertRaises(ValueError):
            proto.loadusr_pins("loadusr python3 esp32_io.py --inputs 99".split())


if __name__ == "__main__":
    unittest.main()

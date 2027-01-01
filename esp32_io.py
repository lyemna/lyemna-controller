#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""LinuxCNC userspace HAL component for an ESP32-S3 used as test I/O over
USB (firmware/esp32_io): buttons, LEDs, potentiometers and touch pads
become HAL pins, to try HAL files and the HAL section's nodes without the
machine's EtherCAT terminals.

    loadusr -Wn esp1 python3 esp32_io.py --name esp1 --port /dev/ttyACM0

Pins (esp1 = --name): in-NN / in-NN-not, touch-N, boot, adc-N (0..1) and
connected, errors (out); out-NN and led-red / -green / -blue (in). While
the board is not connected every input pin reads 0 (in-NN-not too), so
nothing sees a button that isn't there.

Not realtime (5-20 ms) and NOT a safety device: never wire it into the
E-stop chain or the drives' enable. The board turns its outputs off when
it hears nothing from here for 0.5 s.

    python3 esp32_io.py --port /dev/ttyACM0 --monitor   (or --port COM3)

prints the board's state without LinuxCNC, to check the wiring.
"""

import argparse
import sys
import time

from cnc_ui import esp32_io_protocol as proto

BAUD = 115200            # ignored by the ESP32-S3's native USB, needed by pyserial
RECONNECT_S = 1.0
HELLO_RETRY_S = 2.0
STALE_S = 0.5            # no S line for this long: not connected
LOOP_S = 0.005
LOG_EVERY_S = 10.0
MONITOR_EVERY_S = 0.2     # --monitor: a noisy potentiometer doesn't flood the screen


def parse_args(argv):
    parser = argparse.ArgumentParser(description="ESP32-S3 test I/O for LinuxCNC HAL")
    parser.add_argument("--port", required=True, help="/dev/ttyACM0, /dev/serial/by-id/..., or COM3 with --monitor")
    parser.add_argument("--name", default="esp1", help="HAL component name: esp1, esp2...")
    parser.add_argument("--inputs", type=int, default=proto.DEFAULT_INPUTS)
    parser.add_argument("--outputs", type=int, default=proto.DEFAULT_OUTPUTS)
    parser.add_argument("--adcs", type=int, default=proto.DEFAULT_ADCS)
    parser.add_argument("--touches", type=int, default=proto.DEFAULT_TOUCHES)
    parser.add_argument("--monitor", action="store_true", help="print the board's state, without HAL")
    args = parser.parse_args(argv)
    try:
        proto.check_name(args.name)
        proto.check_port(args.port)
        args.counts = proto.Counts(args.inputs, args.outputs, args.adcs, args.touches).check()
    except ValueError as exc:
        parser.error(str(exc))
    return args


class Link:
    """The board's serial port: reconnects by itself, hands out whole
    lines, and drops what is too long to be one."""

    def __init__(self, port, log):
        self.port = port
        self._log = log
        self._serial = None
        self._buffer = b""
        self._next_try = 0.0

    @property
    def is_open(self):
        return self._serial is not None

    def open(self, now):
        if self._serial is not None or now < self._next_try:
            return False
        self._next_try = now + RECONNECT_S
        import serial  # noqa: PLC0415 - pyserial, as pendant.py; only needed with a board

        try:
            self._serial = serial.Serial(self.port, BAUD, timeout=0, write_timeout=0.2)
        except (OSError, serial.SerialException) as exc:
            self._log(f"{self.port}: {exc}")
            return False
        self._buffer = b""
        return True

    def close(self):
        if self._serial is not None:
            try:
                self._serial.close()
            except OSError:
                pass
        self._serial = None

    def write(self, data):
        try:
            self._serial.write(data)
            return True
        except Exception as exc:  # noqa: BLE001 - any serial failure means unplugged
            self._log(f"{self.port}: write failed ({exc}); reconnecting.")
            self.close()
            return False

    def lines(self):
        """Whole lines read so far ([] when none); None when the port failed."""
        try:
            waiting = self._serial.in_waiting
            data = self._serial.read(min(waiting, 4096)) if waiting else b""
        except Exception as exc:  # noqa: BLE001
            self._log(f"{self.port}: read failed ({exc}); reconnecting.")
            self.close()
            return None
        self._buffer += data
        *lines, self._buffer = self._buffer.split(b"\n")
        too_long = len(self._buffer) > proto.LINE_MAX + 2
        if too_long:
            self._buffer = b""
            lines.append(b"\xff" * (proto.LINE_MAX + 3))   # counted as a bad line
        return lines


class Board:
    """What the PC knows of the board: its last valid state, whether its
    H line matched, and how many bad lines it sent."""

    def __init__(self, counts, log):
        self.counts = counts
        self._log = log
        self.state = None
        self.hello_ok = False
        self.errors = 0
        self._last_state = 0.0
        self._last_problem = None

    def reset(self):
        self.state, self.hello_ok, self._last_state = None, False, 0.0

    def feed(self, line, now):
        try:
            item = proto.parse_line(line, self.counts)
        except proto.ProtocolError as exc:
            self.errors += 1
            self._log(f"bad line from the board: {exc}")
            return
        if isinstance(item, proto.Hello):
            problem = proto.check_hello(item, self.counts)
            self.hello_ok = problem is None
            if problem and problem != self._last_problem:
                self._log(problem)
            self._last_problem = problem
        elif self.hello_ok:
            self.state, self._last_state = item, now

    def connected(self, now):
        return self.hello_ok and self.state is not None and now - self._last_state < STALE_S


class RateLog:
    """stderr (LinuxCNC's log), at most one same message per LOG_EVERY_S."""

    def __init__(self, name):
        self._name = name
        self._seen = {}

    def __call__(self, text):
        now = time.monotonic()
        if now - self._seen.get(text, -LOG_EVERY_S) >= LOG_EVERY_S:
            self._seen[text] = now
            print(f"{self._name}: {text}", file=sys.stderr, flush=True)


def _make_pins(name, counts):
    import hal  # noqa: PLC0415 - LinuxCNC's module, only in HAL mode

    comp = hal.component(name)
    kinds = {"bit": hal.HAL_BIT, "float": hal.HAL_FLOAT, "s32": hal.HAL_S32}
    dirs = {"in": hal.HAL_IN, "out": hal.HAL_OUT}
    for full, (kind, direction) in proto.pin_names(name, counts).items():
        comp.newpin(full.split(".", 1)[1], kinds[kind], dirs[direction])
    comp.ready()
    return comp


def _apply(comp, counts, state):
    """The board's state on the HAL pins; every input 0 without one."""
    for i in range(counts.inputs):
        on = bool(state and state.inputs[i])
        comp[f"in-{i:02d}"] = on
        comp[f"in-{i:02d}-not"] = bool(state) and not on
    for i in range(counts.touches):
        comp[f"touch-{i}"] = bool(state and state.touches[i])
    for i in range(counts.adcs):
        comp[f"adc-{i}"] = state.adcs[i] if state else 0.0
    comp["boot"] = bool(state and state.boot)


def run(args):
    log = RateLog(args.name)
    counts = args.counts
    comp = None if args.monitor else _make_pins(args.name, counts)
    link, board = Link(args.port, log), Board(counts, log)
    last_sent, last_line, last_hello = 0.0, None, 0.0
    shown, shown_at = None, 0.0
    try:
        while True:
            now = time.monotonic()
            if not link.is_open:
                board.reset()
                if link.open(now):
                    link.write(proto.ASK_HELLO)
                    last_hello = now
            if link.is_open:
                lines = link.lines()
                for line in lines or ():
                    board.feed(line, now)
                if link.is_open and not board.hello_ok and now - last_hello > HELLO_RETRY_S:
                    link.write(proto.ASK_HELLO)
                    last_hello = now
            connected = board.connected(now)
            state = board.state if connected else None
            if comp is not None:
                _apply(comp, counts, state)
                comp["connected"] = connected
                comp["errors"] = min(board.errors, 2**31 - 1)
                outputs = [bool(comp[f"out-{i:02d}"]) for i in range(counts.outputs)]
                line = proto.outputs_line(outputs, comp["led-red"], comp["led-green"], comp["led-blue"])
            else:
                line = proto.outputs_line([False] * counts.outputs)
                text = _monitor_text(state, board.errors)
                if text != shown and now - shown_at >= MONITOR_EVERY_S:
                    print(text, flush=True)
                    shown, shown_at = text, now
            if link.is_open and board.hello_ok and (line != last_line or now - last_sent >= proto.SEND_PERIOD_S):
                if link.write(line):
                    last_line, last_sent = line, now
            time.sleep(LOOP_S)
    except KeyboardInterrupt:
        pass
    finally:
        if link.is_open:
            link.write(proto.outputs_line([False] * counts.outputs))
        link.close()


def _monitor_text(state, errors):
    if state is None:
        return "not connected"
    ins = "".join("1" if on else "." for on in state.inputs)
    touch = "".join("1" if on else "." for on in state.touches)
    adc = " ".join(f"{v:.2f}" for v in state.adcs)
    return f"in {ins}  touch {touch}  boot {int(state.boot)}  adc {adc}  errors {errors}"


if __name__ == "__main__":
    run(parse_args(sys.argv[1:]))

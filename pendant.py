#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""LinuxCNC userspace HAL component for the ESP32-S3 touch MPG pendant.

Reads the pendant over USB serial or Bluetooth LE (handwheel count, selected
axis, jog step, override sliders, button presses) and sends back DRO
positions and machine state. All machine actions go through HAL pins wired
in pendant.hal.

The pendant is not a safety device: E-stop must stay hard-wired.
"""

import argparse
import asyncio
import re
import sys
import threading
import time
from dataclasses import dataclass

import hal
import serial

AXES = ("x", "y", "z")
DEFAULT_STEPS = "0.001,0.01,0.1,1.0"
BAUD = 115200  # ignored by native USB, required by pyserial
LINE_MAX = 128

# Bluetooth LE: Nordic UART Service layout (src/ble_link.cpp). The host
# writes RX, the pendant notifies TX.
NUS_RX_UUID = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
BLE_CONNECT_TIMEOUT_S = 15.0
BLE_CLOSE_TIMEOUT_S = 3.0
BLE_MIN_CHUNK = 20  # default ATT MTU 23 minus 3 header bytes
BLE_RX_MAX = 4096
MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")

STATUS_INTERVAL_S = 0.05
LINK_TIMEOUT_S = 0.5
REOPEN_INTERVAL_S = 1.0
PULSE_S = 0.1
MODE_SWITCH_TIMEOUT_S = 1.0
LOOP_SLEEP_S = 0.005

FLAG_ESTOP = 1 << 0
FLAG_MACHINE_ON = 1 << 1
FLAG_RUNNING = 1 << 2
FLAG_PAUSED = 1 << 3
FLAG_HOMED = 1 << 4
FLAG_PROBE = 1 << 5
FLAG_FLOOD = 1 << 6
FLAG_MIST = 1 << 7

# Pendant commands, in protocol order (enum Command in src/link.h). Each is
# the HAL pin to pulse, or (state pin, pin if state is true, pin if false).
COMMANDS = (
    ("run", "program-run"),
    ("pause", ("paused", "program-resume", "program-pause")),
    ("stop", "program-stop"),
    ("estop", "estop-activate"),
    ("estop-reset", "estop-reset"),
    ("power", ("machine-on", "power-off", "power-on")),
    ("home-all", "home-all"),
    ("flood", ("flood-is-on", "flood-off", "flood-on")),
    ("mist", ("mist-is-on", "mist-off", "mist-on")),
    ("probe-z", "mdi-probe-z"),
    ("zero-x", "mdi-zero-x"),
    ("zero-y", "mdi-zero-y"),
    ("zero-z", "mdi-zero-z"),
    ("zero-all", "mdi-zero-all"),
    ("goto-x0", "mdi-goto-x0"),
    ("goto-y0", "mdi-goto-y0"),
    ("goto-z0", "mdi-goto-z0"),
)
# Commands that move the machine or change offsets: ignored while a program
# runs, so a stray press cannot interfere with it.
IDLE_ONLY = {"home-all", "probe-z", "zero-x", "zero-y", "zero-z", "zero-all",
             "goto-x0", "goto-y0", "goto-z0"}


def command_pins():
    pins = []
    for _, action in COMMANDS:
        for pin in (action[1:] if isinstance(action, tuple) else (action,)):
            if pin not in pins:
                pins.append(pin)
    return pins

# Machine state read from HAL (bit inputs)
STATE_PINS = ("estop", "machine-on", "running", "paused", "homed", "probe",
              "flood-is-on", "mist-is-on", "is-manual")

INT32_MIN = -(2**31)
INT32_MAX = 2**31 - 1


@dataclass(frozen=True)
class PendantState:
    encoder: int
    axis: int
    step: int
    feed_override: int
    spindle_override: int
    presses: tuple  # one counter per COMMANDS entry


def parse_pendant_line(line, step_count):
    """Parse 'P,enc,axis,step,feed,spindle,<press#>...'; None if invalid."""
    parts = line.strip().split(",")
    if len(parts) != 6 + len(COMMANDS) or parts[0] != "P":
        return None
    try:
        values = [int(p) for p in parts[1:]]
    except ValueError:
        return None
    enc, axis, step, feed, spindle = values[:5]
    presses = tuple(values[5:])
    if not INT32_MIN <= enc <= INT32_MAX:
        return None
    if not 0 <= axis < len(AXES) or not 0 <= step < step_count:
        return None
    if not 0 <= feed <= 999 or not 0 <= spindle <= 999:
        return None
    if not all(0 <= c <= 255 for c in presses):
        return None
    return PendantState(enc, axis, step, feed, spindle, presses)


def int32_delta(new, old):
    """Signed difference of two int32 counters, correct across wrap-around."""
    d = (new - old) & 0xFFFFFFFF
    return d - 2**32 if d >= 2**31 else d


def wrap_int32(value):
    return ((value + 2**31) & 0xFFFFFFFF) - 2**31


def format_status_line(positions, flags, feed_percent, spindle_percent,
                       machine_positions):
    """Work positions first, machine positions last (see src/link.h)."""
    pos = ",".join("%.4f" % p for p in positions)
    mpos = ",".join("%.4f" % p for p in machine_positions)
    return "D,%s,%d,%d,%d,%s\n" % (pos, flags, feed_percent, spindle_percent, mpos)


def clamp_percent(value):
    return max(0, min(999, int(round(value * 100.0))))


class PendantBridge:
    """Pendant state -> HAL pins. Kept free of serial I/O for testing."""

    def __init__(self, comp, steps, counts_per_detent, max_delta):
        self.comp = comp
        self.steps = steps
        self.counts_per_detent = counts_per_detent
        self.max_delta = max_delta
        self.last = None
        self.last_rx = 0.0
        self.raw_total = 0
        self.pulse_until = {}
        self.home_deadline = None  # home-all waiting for manual mode

    def on_line(self, line, now):
        state = parse_pendant_line(line, len(self.steps))
        if state is None:
            return
        self.last_rx = now
        prev = self.last
        self.last = state
        if prev is None:
            # First packet after (re)connect: take it as the baseline so
            # nothing jumps, and leave LinuxCNC's overrides untouched.
            self.comp["connected"] = True
            self._apply_selection(state)
            return

        delta = int32_delta(state.encoder, prev.encoder)
        if abs(delta) <= self.max_delta:
            self.raw_total += delta
        self.comp["jog-counts"] = wrap_int32(self.raw_total // self.counts_per_detent)
        self._apply_selection(state)

        if state.feed_override != prev.feed_override:
            self.comp["feed-override-counts"] = state.feed_override
        if state.spindle_override != prev.spindle_override:
            self.comp["spindle-override-counts"] = state.spindle_override

        for (name, action), new, old in zip(COMMANDS, state.presses, prev.presses):
            if new != old:
                self._command(name, action, now)

    def _command(self, name, action, now):
        if name in IDLE_ONLY and self.comp["running"]:
            return
        if name == "home-all":
            # LinuxCNC refuses to home in Auto/MDI mode, and halui does not
            # switch for us: ask for Manual first, home once it is active.
            self._pulse("mode-manual", now)
            self.home_deadline = now + MODE_SWITCH_TIMEOUT_S
            return
        if isinstance(action, tuple):
            state_pin, pin_if_true, pin_if_false = action
            action = pin_if_true if self.comp[state_pin] else pin_if_false
        self._pulse(action, now)

    def _apply_selection(self, state):
        self.comp["jog-scale"] = self.steps[state.step]
        for i, axis in enumerate(AXES):
            self.comp["jog-enable-" + axis] = i == state.axis

    def _pulse(self, pin, now):
        self.comp[pin] = True
        self.pulse_until[pin] = now + PULSE_S

    def disconnect(self):
        self.last = None
        self.home_deadline = None
        self.comp["connected"] = False
        for axis in AXES:
            self.comp["jog-enable-" + axis] = False

    def update(self, now):
        if self.last is not None and now - self.last_rx > LINK_TIMEOUT_S:
            self.disconnect()
        if self.home_deadline is not None:
            if self.comp["is-manual"] and not self.comp["running"]:
                self.home_deadline = None
                self._pulse("home-all", now)
            elif now >= self.home_deadline:
                self.home_deadline = None
                print("pendant: home-all dropped, machine did not enter manual mode",
                      file=sys.stderr)
        for pin, until in list(self.pulse_until.items()):
            if now >= until:
                self.comp[pin] = False
                del self.pulse_until[pin]

    def status_line(self):
        c = self.comp
        flags = 0
        flags |= FLAG_ESTOP if c["estop"] else 0
        flags |= FLAG_MACHINE_ON if c["machine-on"] else 0
        flags |= FLAG_RUNNING if c["running"] else 0
        flags |= FLAG_PAUSED if c["paused"] else 0
        flags |= FLAG_HOMED if c["homed"] else 0
        flags |= FLAG_PROBE if c["probe"] else 0
        flags |= FLAG_FLOOD if c["flood-is-on"] else 0
        flags |= FLAG_MIST if c["mist-is-on"] else 0
        positions = [c["pos-" + a] for a in AXES]
        machine_positions = [c["mpos-" + a] for a in AXES]
        return format_status_line(positions, flags,
                                  clamp_percent(c["feed-override-value"]),
                                  clamp_percent(c["spindle-override-value"]),
                                  machine_positions)


def create_component(name):
    comp = hal.component(name)
    comp.newpin("connected", hal.HAL_BIT, hal.HAL_OUT)
    comp.newpin("jog-counts", hal.HAL_S32, hal.HAL_OUT)
    comp.newpin("jog-scale", hal.HAL_FLOAT, hal.HAL_OUT)
    for axis in AXES:
        comp.newpin("jog-enable-" + axis, hal.HAL_BIT, hal.HAL_OUT)
        comp.newpin("pos-" + axis, hal.HAL_FLOAT, hal.HAL_IN)
        comp.newpin("mpos-" + axis, hal.HAL_FLOAT, hal.HAL_IN)
    comp.newpin("feed-override-counts", hal.HAL_S32, hal.HAL_OUT)
    comp.newpin("spindle-override-counts", hal.HAL_S32, hal.HAL_OUT)
    comp.newpin("feed-override-value", hal.HAL_FLOAT, hal.HAL_IN)
    comp.newpin("spindle-override-value", hal.HAL_FLOAT, hal.HAL_IN)
    for pin in command_pins() + ["mode-manual"]:
        comp.newpin(pin, hal.HAL_BIT, hal.HAL_OUT)
    for pin in STATE_PINS:
        comp.newpin(pin, hal.HAL_BIT, hal.HAL_IN)
    comp.ready()
    return comp


def open_port(path):
    port = serial.Serial()
    port.port = path
    port.baudrate = BAUD
    port.timeout = 0
    port.write_timeout = 0.1
    # Leave DTR/RTS as the kernel sets them on open (both on). The ESP32-S3
    # USB serial resets the chip when RTS is on and DTR off, which is what
    # pyserial passes through if told to clear DTR before RTS.
    port.open()
    return port


class SerialTransport:
    """Pendant over the USB serial port."""

    def __init__(self, path):
        self.name = path
        self.port = open_port(path)

    def read(self):
        return self.port.read(512)

    def write(self, data):
        """False if the line was dropped (pendant not reading, e.g. booting)."""
        try:
            self.port.write(data)
            return True
        except serial.SerialTimeoutException:
            return False

    def close(self):
        self.port.close()


def split_chunks(data, size):
    return [data[i:i + size] for i in range(0, len(data), size)]


class BleTransport:
    """Pendant over Bluetooth LE, by MAC address.

    bleak is asyncio-only, so it runs on its own event loop in a background
    thread and read()/write() never block the HAL loop: notified bytes are
    queued, writes are handed to the BLE thread, and a write is dropped
    (False) while the previous one is still in flight. A failed or timed-out
    connection, or a lost link, is raised as OSError from read()/write() so
    the main loop reconnects.

    The pendant must already be paired (bonded with its passkey, see
    README): its characteristics only work over an authenticated, encrypted
    link, so an unpaired or look-alike device never exchanges data.
    """

    def __init__(self, address, client_cls=None):
        if client_cls is None:
            from bleak import BleakClient as client_cls  # only needed for --ble
        self.name = address
        self._rx = bytearray()
        self._lock = threading.Lock()
        self._error = None
        self._client = None
        self._chunk = BLE_MIN_CHUNK
        self._pending = None
        self._deadline = time.monotonic() + BLE_CONNECT_TIMEOUT_S
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever,
                                        name="pendant-ble", daemon=True)
        self._thread.start()
        self._connecting = asyncio.run_coroutine_threadsafe(
            self._connect(client_cls, address), self._loop)

    async def _connect(self, client_cls, address):
        client = client_cls(address, disconnected_callback=self._on_disconnect,
                            timeout=BLE_CONNECT_TIMEOUT_S)
        await client.connect()
        # BlueZ only reports the negotiated MTU after this (private in bleak
        # 0.22); without it, writes stay at the safe 20-byte size.
        acquire = getattr(getattr(client, "_backend", None), "_acquire_mtu", None)
        if acquire is not None:
            try:
                await acquire()
            except Exception:  # noqa: BLE001 - optional optimisation only
                pass
        await client.start_notify(NUS_TX_UUID, self._on_notify)
        self._chunk = max(BLE_MIN_CHUNK, int(getattr(client, "mtu_size", 23)) - 3)
        self._client = client

    def _on_notify(self, _characteristic, data):
        with self._lock:
            if len(self._rx) + len(data) > BLE_RX_MAX:
                self._rx.clear()  # nobody reading: drop rather than grow
            self._rx += data

    def _on_disconnect(self, _client):
        self._error = OSError("Bluetooth link lost")

    def _check(self):
        if self._error is not None:
            raise self._error
        if self._client is None and self._connecting.done():
            exc = self._connecting.exception()
            if exc is not None:
                raise OSError("Bluetooth connect failed: %s" % exc)
        if self._client is None and time.monotonic() > self._deadline:
            raise OSError("Bluetooth connect timed out")
        if self._pending is not None and self._pending.done():
            exc = self._pending.exception()
            self._pending = None
            if exc is not None:
                raise OSError("Bluetooth write failed: %s" % exc)

    def read(self):
        self._check()
        with self._lock:
            data = bytes(self._rx)
            self._rx.clear()
        return data

    def write(self, data):
        self._check()
        if self._client is None or self._pending is not None:
            return False
        self._pending = asyncio.run_coroutine_threadsafe(self._write(data), self._loop)
        return True

    async def _write(self, data):
        for chunk in split_chunks(data, self._chunk):
            await self._client.write_gatt_char(NUS_RX_UUID, chunk, response=False)

    def close(self):
        async def disconnect():
            if self._client is not None:
                await self._client.disconnect()

        self._connecting.cancel()
        try:
            asyncio.run_coroutine_threadsafe(disconnect(), self._loop).result(
                timeout=BLE_CLOSE_TIMEOUT_S)
        except Exception:  # noqa: BLE001 - closing anyway
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=BLE_CLOSE_TIMEOUT_S)


def parse_mac(text):
    mac = text.strip().upper()
    if not MAC_RE.match(mac):
        raise argparse.ArgumentTypeError("expected a MAC address like 44:BD:8D:61:26:5E")
    return mac


def open_transport(args):
    if args.ble:
        return BleTransport(args.ble)
    return SerialTransport(args.port)


def parse_steps(text):
    steps = [float(s) for s in text.split(",")]
    if len(steps) != 4 or any(s <= 0 for s in steps):
        raise argparse.ArgumentTypeError("need exactly 4 positive increments")
    return steps


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", default="/dev/ttyACM0",
                        help="serial device (prefer a /dev/serial/by-id/ path)")
    parser.add_argument("--ble", type=parse_mac, metavar="MAC",
                        help="use Bluetooth LE instead of --port: the paired "
                             "pendant's MAC address (see README)")
    parser.add_argument("--name", default="pendant", help="HAL component name")
    parser.add_argument("--steps", type=parse_steps, default=parse_steps(DEFAULT_STEPS),
                        help="4 jog increments in machine units, comma separated")
    parser.add_argument("--counts-per-detent", type=int, default=4,
                        help="encoder counts per wheel click (4 for x4 decoding)")
    parser.add_argument("--max-delta", type=int, default=4000,
                        help="ignore encoder jumps larger than this per packet")
    args = parser.parse_args(argv)
    if args.counts_per_detent < 1:
        parser.error("--counts-per-detent must be >= 1")
    if args.ble:
        try:
            import bleak  # noqa: F401
        except ImportError:
            parser.error("--ble needs bleak: sudo apt install python3-bleak")

    comp = create_component(args.name)
    bridge = PendantBridge(comp, args.steps, args.counts_per_detent, args.max_delta)
    port = None
    next_open = 0.0
    next_status = 0.0
    buf = b""

    try:
        while True:
            now = time.monotonic()
            if port is None and now >= next_open:
                try:
                    port = open_transport(args)
                    buf = b""
                    print("pendant: opened %s" % port.name, file=sys.stderr)
                except (serial.SerialException, OSError):
                    next_open = now + REOPEN_INTERVAL_S

            if port is not None:
                try:
                    buf += port.read()
                    while b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        bridge.on_line(raw.decode("ascii", "replace"), now)
                    if len(buf) > LINE_MAX:
                        buf = b""  # garbage without newline
                    if now >= next_status:
                        next_status = now + STATUS_INTERVAL_S
                        # A dropped status line (link busy) is fine: the
                        # next one follows in STATUS_INTERVAL_S.
                        port.write(bridge.status_line().encode("ascii"))
                except (serial.SerialException, OSError) as exc:
                    print("pendant: lost %s (%s), retrying" % (port.name, exc),
                          file=sys.stderr)
                    port.close()
                    port = None
                    bridge.disconnect()
                    next_open = now + REOPEN_INTERVAL_S

            bridge.update(now)
            time.sleep(LOOP_SLEEP_S)
    except KeyboardInterrupt:
        pass
    finally:
        bridge.disconnect()
        if port is not None:
            port.close()


if __name__ == "__main__":
    main()

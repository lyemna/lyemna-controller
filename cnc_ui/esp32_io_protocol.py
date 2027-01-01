# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ESP32 test I/O: the line protocol between the board (firmware/esp32_io)
and its HAL component (esp32_io.py). No Qt and no `hal`, so it can be
tested on any PC. See docs/dev/esp32-io.md.

Board -> PC, ASCII lines of at most LINE_MAX characters ending in "\\n":

    H esp32_io <protocol> <inputs> <outputs> <adcs> <touches>
        who it is and how many of each it has (at start and after "?").
    S <inputs hex> <touches hex> <boot 0|1> <adc0> <adc1> ...
        its state: on a digital change (after a 5 ms debounce) and every
        50 ms. Bit n of a mask is input n; an input is 1 when it is
        closed to GND. ADC values are raw, 0..ADC_MAX.

PC -> board:

    O <outputs hex> <rgb 0..7>   outputs, and the RGB LED's red (1),
                                 green (2) and blue (4); sent on a change
                                 and every 100 ms. Without one for
                                 WATCHDOG_MS, the board turns every
                                 output off.
    ?                            asks for the H line again.

Everything read from the board is checked: a line that doesn't parse, or
holds a bit or value the board can't have, is refused (ProtocolError)
and counted, never half applied.
"""

import re
from dataclasses import dataclass

PROTOCOL = 1
LINE_MAX = 96
ADC_MAX = 4095
WATCHDOG_MS = 500
SEND_PERIOD_S = 0.1
MAX_INPUTS = 32
MAX_OUTPUTS = 32
MAX_ADCS = 8
MAX_TOUCHES = 8

# Pins of the firmware's default map (firmware/esp32_io/src/pins.h). The
# HAL component makes this many pins unless told otherwise, and checks
# the board's H line against them.
DEFAULT_INPUTS = 10
DEFAULT_OUTPUTS = 8
DEFAULT_ADCS = 4
DEFAULT_TOUCHES = 2

# HAL names: esp1, esp2... so the HAL editor knows their pins
# (hal_catalog) before LinuxCNC runs.
NAME_RE = re.compile(r"^esp\d{1,2}$")
# Serial ports: Linux USB serial (ttyACM / ttyUSB, or a stable by-id
# link) and, for --monitor on a Windows PC, COM ports.
PORT_RE = re.compile(r"^(/dev/tty(ACM|USB)\d{1,3}|/dev/serial/by-id/[A-Za-z0-9_.:+-]{1,160}|COM\d{1,3})$")
_HEX = re.compile(r"^[0-9a-fA-F]{1,8}$")
_DEC = re.compile(r"^\d{1,5}$")


class ProtocolError(ValueError):
    """A line from the board that can't be used; str() says why."""


@dataclass(frozen=True)
class Counts:
    inputs: int = DEFAULT_INPUTS
    outputs: int = DEFAULT_OUTPUTS
    adcs: int = DEFAULT_ADCS
    touches: int = DEFAULT_TOUCHES

    def check(self):
        """self, or ValueError when a count is out of range."""
        for value, top, what in ((self.inputs, MAX_INPUTS, "inputs"), (self.outputs, MAX_OUTPUTS, "outputs"),
                                 (self.adcs, MAX_ADCS, "ADC inputs"), (self.touches, MAX_TOUCHES, "touch inputs")):
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= top:
                raise ValueError(f"{what}: 0 to {top}.")
        return self


@dataclass(frozen=True)
class Hello:
    protocol: int
    counts: Counts


@dataclass(frozen=True)
class State:
    inputs: tuple      # bools, input 0 first
    touches: tuple     # bools
    boot: bool
    adcs: tuple        # 0.0 .. 1.0


def _mask(text, count, what):
    if not _HEX.match(text):
        raise ProtocolError(f"{what}: not a hex mask.")
    value = int(text, 16)
    if value >> count:
        raise ProtocolError(f"{what}: a bit above its {count} pins.")
    return tuple(bool(value >> i & 1) for i in range(count))


def _number(text, what):
    if not _DEC.match(text):
        raise ProtocolError(f"{what}: not a number.")
    return int(text)


def parse_line(raw, counts):
    """A Hello or a State from one line (bytes or str) of the board;
    ProtocolError when it isn't a valid line for `counts`."""
    if isinstance(raw, bytes):
        if len(raw) > LINE_MAX + 2:
            raise ProtocolError("Line too long.")
        try:
            raw = raw.decode("ascii")
        except UnicodeDecodeError:
            raise ProtocolError("Not ASCII.") from None
    line = raw.strip()
    if not line:
        raise ProtocolError("Empty line.")
    if len(line) > LINE_MAX:
        raise ProtocolError("Line too long.")
    words = line.split()
    if words[0] == "H":
        if len(words) != 7 or words[1] != "esp32_io":
            raise ProtocolError("Bad H line.")
        numbers = [_number(w, "H") for w in words[2:]]
        try:
            board = Counts(*numbers[1:]).check()
        except ValueError as exc:
            raise ProtocolError(f"H: {exc}") from None
        return Hello(numbers[0], board)
    if words[0] == "S":
        if len(words) != 4 + counts.adcs:
            raise ProtocolError(f"S line: {len(words) - 4} ADC values, expected {counts.adcs}.")
        inputs = _mask(words[1], counts.inputs, "Inputs")
        touches = _mask(words[2], counts.touches, "Touch inputs")
        if words[3] not in ("0", "1"):
            raise ProtocolError("BOOT: 0 or 1.")
        adcs = []
        for word in words[4:]:
            value = _number(word, "ADC")
            if value > ADC_MAX:
                raise ProtocolError(f"ADC: above {ADC_MAX}.")
            adcs.append(value / ADC_MAX)
        return State(inputs, touches, words[3] == "1", tuple(adcs))
    raise ProtocolError(f"Unknown line {words[0][:8]!r}.")


def check_hello(hello, counts):
    """None when the board matches what the component was started with,
    else the problem, for the log."""
    if hello.protocol != PROTOCOL:
        return f"Board speaks protocol {hello.protocol}, this component {PROTOCOL}: flash firmware/esp32_io again."
    if hello.counts != counts:
        b = hello.counts
        return (f"Board has {b.inputs} inputs, {b.outputs} outputs, {b.adcs} ADC, {b.touches} touch; "
                f"started with {counts.inputs}, {counts.outputs}, {counts.adcs}, {counts.touches}.")
    return None


def outputs_line(outputs, red=False, green=False, blue=False):
    """The O line for `outputs` (bools, output 0 first) and the RGB LED."""
    mask = 0
    for i, on in enumerate(outputs):
        if on:
            mask |= 1 << i
    rgb = (1 if red else 0) | (2 if green else 0) | (4 if blue else 0)
    return f"O {mask:x} {rgb}\n".encode("ascii")


ASK_HELLO = b"?\n"


def check_name(name):
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ValueError("The name must be esp followed by a number: esp1, esp2...")
    return name


def check_port(port):
    if not isinstance(port, str) or not PORT_RE.match(port) or ".." in port:
        raise ValueError("The port must be /dev/ttyACM0, /dev/ttyUSB0, /dev/serial/by-id/... or COM3.")
    return port


_COUNT_FLAGS = {"--inputs": "inputs", "--outputs": "outputs", "--adcs": "adcs", "--touches": "touches"}


def loadusr_name(words):
    """The HAL name an esp32_io.py loadusr line gives (esp1 by default),
    or None when it is not a valid one."""
    script = next((i for i, w in enumerate(words) if w.endswith("esp32_io.py")), None)
    if script is None:
        return None
    args = words[script + 1:]
    name = next((value for flag, value in zip(args, args[1:]) if flag == "--name"), "esp1")
    return name if NAME_RE.match(name) else None


def loadusr_pins(words):
    """{pin: (type, direction)} of the esp32_io.py a HAL file's loadusr
    line starts (its words), so the HAL section knows every pin before
    LinuxCNC runs; ValueError when its name or counts are wrong."""
    script = next((i for i, w in enumerate(words) if w.endswith("esp32_io.py")), None)
    if script is None:
        raise ValueError("Not an esp32_io.py line.")
    args, name, counts = words[script + 1:], "esp1", {}
    for flag, value in zip(args, args[1:]):
        if flag == "--name":
            name = check_name(value)
        elif flag in _COUNT_FLAGS:
            if not _DEC.match(value):
                raise ValueError(f"{flag}: not a number.")
            counts[_COUNT_FLAGS[flag]] = int(value)
    return pin_names(name, Counts(**counts).check())


def pin_names(name, counts):
    """{pin: (type, direction)} of the component's HAL pins, for the HAL
    component and the HAL editor's catalog."""
    pins = {}
    for i in range(counts.inputs):
        pins[f"{name}.in-{i:02d}"] = ("bit", "out")
        pins[f"{name}.in-{i:02d}-not"] = ("bit", "out")
    for i in range(counts.touches):
        pins[f"{name}.touch-{i}"] = ("bit", "out")
    for i in range(counts.adcs):
        pins[f"{name}.adc-{i}"] = ("float", "out")
    for i in range(counts.outputs):
        pins[f"{name}.out-{i:02d}"] = ("bit", "in")
    pins[f"{name}.boot"] = ("bit", "out")
    for colour in ("red", "green", "blue"):
        pins[f"{name}.led-{colour}"] = ("bit", "in")
    pins[f"{name}.connected"] = ("bit", "out")
    pins[f"{name}.errors"] = ("s32", "out")
    return pins

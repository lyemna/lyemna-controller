# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""What the HAL node page knows about HAL components and pins (no Qt).

COMPONENTS: the realtime components the page can add (loadrt + addf), by
category, with every pin's type and direction, so a new node shows all
its pins and a wire to it can be checked before HAL sees it. The pin
lists follow the LinuxCNC 2.9 man pages (section 9).

SYSTEM_PINS: types and directions of the pins LinuxCNC itself makes
(motion, joints, axes, spindles, iocontrol, halui) and of the EtherCAT
terminals' usual pins, matched by pattern. A pin none of these know gets
its direction from the HAL file (net arrows, the order of the pins) and
its type from the other pins on its signal; the live HAL replaces all of
it when LinuxCNC runs (hal_graph.build_graph's `live`).
"""

import re

BIT, FLOAT, S32, U32 = "bit", "float", "s32", "u32"
IN, OUT, IO = "in", "out", "io"


def _pins(*specs):
    """("in0 in1", BIT, IN), ... -> [(name, type, dir), ...]."""
    out = []
    for names, kind, direction in specs:
        out += [(name, kind, direction) for name in names.split()]
    return tuple(out)


_GATE = _pins(("in0 in1", BIT, IN), ("out", BIT, OUT))

# name: (category, description, pins, function suffix ("" = the instance's
# own name, as for every one-function component)).
COMPONENTS = {
    "and2": ("Logic", "Output on when both inputs are on", _GATE, ""),
    "or2": ("Logic", "Output on when either input is on", _GATE, ""),
    "xor2": ("Logic", "Output on when exactly one input is on", _GATE, ""),
    "not": ("Logic", "Inverts a bit", _pins(("in", BIT, IN), ("out", BIT, OUT)), ""),
    "flipflop": ("Logic", "D flip-flop with set and reset",
                 _pins(("data clk set reset", BIT, IN), ("out out-not", BIT, OUT)), ""),
    "edge": ("Logic", "A pulse on a rising and/or falling edge",
             _pins(("in in-edge both", BIT, IN), ("out-width-ns", S32, IN),
                   ("out out-invert", BIT, OUT), ("time-left-ns", S32, OUT)), ""),
    "toggle": ("Logic", "Each press flips the output",
               _pins(("in", BIT, IN), ("debounce", U32, IN), ("out", BIT, OUT)), ""),
    "select8": ("Logic", "One of eight outputs on, picked by a number",
                _pins(("sel", S32, IN), ("enable", BIT, IN),
                      ("out0 out1 out2 out3 out4 out5 out6 out7", BIT, OUT)), ""),
    "timedelay": ("Timing", "Output follows the input after a delay",
                  _pins(("in", BIT, IN), ("delay-on delay-off", FLOAT, IN),
                        ("out", BIT, OUT), ("elapsed", FLOAT, OUT)), ""),
    "oneshot": ("Timing", "A pulse of a set width on an edge",
                _pins(("in reset retriggerable rising falling", BIT, IN), ("width", FLOAT, IN),
                      ("out out-not", BIT, OUT), ("time-left", FLOAT, OUT)), ""),
    "scale": ("Math", "out = in x gain + offset",
              _pins(("in gain offset", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "sum2": ("Math", "out = in0 x gain0 + in1 x gain1 + offset",
             _pins(("in0 in1 gain0 gain1 offset", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "mult2": ("Math", "out = in0 x in1", _pins(("in0 in1", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "abs": ("Math", "Absolute value and sign",
            _pins(("in", FLOAT, IN), ("out", FLOAT, OUT), ("sign is-positive is-negative", BIT, OUT)), ""),
    "limit1": ("Math", "Clamps a value between min and max",
               _pins(("in min max", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "lowpass": ("Math", "Smooths a value", _pins(("in gain", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "ddt": ("Math", "Rate of change", _pins(("in", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "mux2": ("Math", "Picks one of two values",
             _pins(("sel", BIT, IN), ("in0 in1", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "mux4": ("Math", "Picks one of four values",
             _pins(("sel0 sel1", BIT, IN), ("in0 in1 in2 in3", FLOAT, IN), ("out", FLOAT, OUT)), ""),
    "comp": ("Compare", "Compares two values",
             _pins(("in0 in1 hyst", FLOAT, IN), ("out equal", BIT, OUT)), ""),
    "wcomp": ("Compare", "Is a value inside a window",
              _pins(("in min max", FLOAT, IN), ("out under over", BIT, OUT)), ""),
    "near": ("Compare", "Are two values close",
             _pins(("in1 in2 scale difference", FLOAT, IN), ("out", BIT, OUT)), ""),
    "conv_float_s32": ("Convert", "float to s32",
                       _pins(("in", FLOAT, IN), ("out", S32, OUT), ("out-of-range", BIT, OUT)), ""),
    "conv_s32_float": ("Convert", "s32 to float", _pins(("in", S32, IN), ("out", FLOAT, OUT)), ""),
    "conv_bit_s32": ("Convert", "bit to s32", _pins(("in", BIT, IN), ("out", S32, OUT)), ""),
    "conv_s32_bit": ("Convert", "s32 to bit",
                     _pins(("in", S32, IN), ("out", BIT, OUT), ("out-of-range", BIT, OUT)), ""),
    "conv_u32_float": ("Convert", "u32 to float", _pins(("in", U32, IN), ("out", FLOAT, OUT)), ""),
    "siggen": ("Generator", "Sine, square, triangle... waves",
               _pins(("frequency amplitude offset", FLOAT, IN), ("reset", BIT, IN),
                     ("sine cosine triangle sawtooth square", FLOAT, OUT), ("clock", BIT, OUT)), "update"),
}

CATEGORIES = ("Logic", "Timing", "Math", "Compare", "Convert", "Generator")


def landing_pin(comp, kind, want):
    """The pin of a new `comp` that a wire dropped on empty graph lands on:
    its first pin of direction `want` (IN for a wire from an output, OUT
    for one from an input) and of type `kind` (any type when the dragged
    pin's type isn't known). None when it has no such pin, so the drop
    menu can leave the component out instead of adding a node HAL would
    refuse to wire."""
    entry = COMPONENTS.get(comp)
    if entry is None or want not in (IN, OUT):
        return None
    for name, pin_type, direction in entry[2]:
        if direction == want and (not kind or pin_type == kind):
            return name
    return None

# Pins LinuxCNC makes, first match wins (more specific patterns first).
_SYSTEM = [
    (r"joint\.\d+\.(motor-pos-cmd|vel-cmd|pos-cmd|acc-cmd|f-error)", FLOAT, OUT),
    (r"joint\.\d+\.(motor-pos-fb|home-offset)", FLOAT, IN),
    (r"joint\.\d+\.(amp-enable-out|homing|homed|in-position|active|faulted|f-errored)", BIT, OUT),
    (r"joint\.\d+\.(home-sw-in|neg-lim-sw-in|pos-lim-sw-in|amp-fault-in|index-enable"
     r"|jog-enable|jog-vel-mode)", BIT, IN),
    (r"joint\.\d+\.jog-counts", S32, IN),
    (r"joint\.\d+\.jog-scale", FLOAT, IN),
    (r"axis\.[a-z]\.(jog-enable|jog-vel-mode)", BIT, IN),
    (r"axis\.[a-z]\.jog-counts", S32, IN),
    (r"axis\.[a-z]\.jog-scale", FLOAT, IN),
    (r"axis\.[a-z]\.pos-cmd", FLOAT, OUT),
    (r"iocontrol\.0\.(emc-enable-in|tool-changed|tool-prepared|lube_level)", BIT, IN),
    (r"iocontrol\.0\.(user-enable-out|user-request-enable|tool-change|tool-prepare"
     r"|coolant-mist|coolant-flood|lube)", BIT, OUT),
    (r"iocontrol\.0\.(tool-number|tool-prep-number|tool-prep-pocket)", S32, OUT),
    (r"motion\.digital-in-\d+", BIT, IN),
    (r"motion\.digital-out-\d+", BIT, OUT),
    (r"motion\.analog-in-\d+", FLOAT, IN),
    (r"motion\.analog-out-\d+", FLOAT, OUT),
    (r"motion\.(feed-inhibit|feed-hold|probe-input|adaptive-feed|enable)", BIT, IN),
    (r"motion\.(is-all-homed|motion-enabled|in-position|coord-mode|coord-error|on-soft-limit"
     r"|program-line)", BIT, OUT),
    (r"motion\.(current-vel|requested-vel|distance-to-go)", FLOAT, OUT),
    (r"spindle\.\d+\.(on|forward|reverse|brake|orient|locked)", BIT, OUT),
    (r"spindle\.\d+\.(speed-out|speed-out-rps|speed-out-abs|speed-out-rps-abs|speed-cmd-rps)", FLOAT, OUT),
    (r"spindle\.\d+\.(speed-in|revs)", FLOAT, IN),
    (r"spindle\.\d+\.(at-speed|inhibit|amp-fault-in|index-enable|is-oriented)", BIT, IN),
    (r"halui\..*\.(value|pos-feedback|pos-relative|pos-commanded)", FLOAT, OUT),
    (r"halui\..*\.counts", S32, IN),
    (r"halui\..*\.scale", FLOAT, IN),
    (r"halui\.(.*\.)?(is-[a-z-]+)", BIT, OUT),
    (r"halui\..*", BIT, IN),
    # The controller's own component (cnc_ui/ui_hal.py).
    (r"lyemna-ui\.mpg-on", BIT, IN),
    (r"lyemna-ui\.error", BIT, OUT),
    # ESP32 test I/O (esp32_io.py, cnc_ui/esp32_io_protocol.pin_names).
    (r"esp\d{1,2}\.(in-\d{2}(-not)?|touch-\d|boot|connected)", BIT, OUT),
    (r"esp\d{1,2}\.adc-\d", FLOAT, OUT),
    (r"esp\d{1,2}\.errors", S32, OUT),
    (r"esp\d{1,2}\.(out-\d{2}|led-(red|green|blue))", BIT, IN),
    (r"lcec\.\d+\.all-op", BIT, OUT),
    (r"lcec\.\d+\.[^.]+\.din-\d+(-not)?", BIT, OUT),
    (r"lcec\.\d+\.[^.]+\.dout-\d+", BIT, IN),
    (r"lcec\.\d+\.[^.]+\.ain-\d+-val", FLOAT, OUT),
    (r"lcec\.\d+\.[^.]+\.aout-\d+-value", FLOAT, IN),
]
_SYSTEM = [(re.compile(pattern + r"$"), kind, direction) for pattern, kind, direction in _SYSTEM]


def system_pin(name):
    """(type, dir) of a pin LinuxCNC makes, or None."""
    for pattern, kind, direction in _SYSTEM:
        if pattern.match(name):
            return kind, direction
    return None


def component_pin(comp, short):
    """(type, dir) of a catalog component's pin, or None."""
    entry = COMPONENTS.get(comp)
    if entry is None:
        return None
    for name, kind, direction in entry[2]:
        if name == short:
            return kind, direction
    return None


def search(text):
    """Catalog components whose name, category or description contain
    every word of `text` (case ignored), in catalog order."""
    words = text.lower().split()
    found = []
    for name, (category, description, _pins_, _f) in COMPONENTS.items():
        haystack = f"{name} {category} {description}".lower()
        if all(w in haystack for w in words):
            found.append(name)
    return found

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""What each controller button is in LinuxCNC terms: its halui pin (the HAL
pin a physical button can drive) and the G-code or command it sends.

Shown in the buttons' tooltips when HAL commands is on (the HAL section's
switch, saved in interface_config), so the operator or the integrator can
see which halui pin to wire a pendant or panel button to. The HAL section's
Run (no LinuxCNC) uses UI_PINS too: a rising edge on one of these halui
pins in the graph presses the same button in the UI.

No Qt here, so it can be tested on its own (tests/test_hal_hints.py).
"""

# key -> [(label, text)]: the lines a button's tooltip gets. "{axis}" and
# "{AXIS}" are filled in by hint(key, axis=...).
_HINTS = {
    "play": [("halui", "halui.program.run (a rising edge runs the loaded program)"),
             ("halcmd", "setp halui.program.run 1, then 0")],
    "pause": [("halui", "halui.program.pause / halui.program.resume"),
              ("halui", "halui.program.is-paused (state)")],
    "stop": [("halui", "halui.program.stop"),
             ("halcmd", "setp halui.program.stop 1, then 0")],
    "estop": [("halui", "halui.estop.activate / halui.estop.reset"),
              ("halui", "halui.estop.is-activated (state)"),
              ("HAL", "the hardware chain: iocontrol.0.emc-enable-in")],
    "power": [("halui", "halui.machine.on / halui.machine.off"),
              ("halui", "halui.machine.is-on (state)")],
    "home_all": [("halui", "halui.home-all"),
                 ("halui", "halui.joint.<n>.is-homed (state)")],
    "home_axis": [("halui", "halui.joint.<n>.home (the joints of {AXIS})"),
                  ("HAL", "joint.<n>.homed (state)")],
    "jog_plus": [("halui", "halui.axis.{axis}.plus (held: jogs at halui.axis.jog-speed)"),
                 ("halui", "halui.axis.{axis}.increment-plus (a step of halui.axis.{axis}.increment)")],
    "jog_minus": [("halui", "halui.axis.{axis}.minus (held: jogs at halui.axis.jog-speed)"),
                  ("halui", "halui.axis.{axis}.increment-minus (a step of halui.axis.{axis}.increment)")],
    "jog_stop": [("halui", "release halui.axis.<l>.plus / .minus")],
    "goto_zero": [("G-code", "G90 G0 {AXIS}0 (in the active workspace)")],
    "goto_xyz": [("G-code", "G90 G53 G0 Z<home>, then G90 G0 X0 Y0, then G90 G0 Z0")],
    "g30": [("G-code", "G90 G53 G0 Z#5183, then G90 G30; set with G30.1")],
    "zero": [("G-code", "G10 L20 P0 {AXIS}0 (touch off in the active workspace)")],
    "spindle_fwd": [("halui", "halui.spindle.0.forward"), ("G-code", "M3 S<rpm>"),
                    ("HAL", "spindle.0.forward (out)")],
    "spindle_rev": [("halui", "halui.spindle.0.reverse"), ("G-code", "M4 S<rpm>"),
                    ("HAL", "spindle.0.reverse (out)")],
    "spindle_stop": [("halui", "halui.spindle.0.stop"), ("G-code", "M5"),
                     ("HAL", "spindle.0.on (out)")],
    "flood": [("halui", "halui.flood.on / halui.flood.off"), ("G-code", "M8 / M9"),
              ("HAL", "iocontrol.0.coolant-flood (out)")],
    "mist": [("halui", "halui.mist.on / halui.mist.off"), ("G-code", "M7 / M9"),
             ("HAL", "iocontrol.0.coolant-mist (out)")],
    "feed_override": [("halui", "halui.feed-override.increase / .decrease / .direct-value"),
                      ("halui", "halui.feed-override.value (state)")],
    "spindle_override": [("halui", "halui.spindle.0.override.increase / .decrease"),
                         ("halui", "halui.spindle.0.override.value (state)")],
}

KEYS = frozenset(_HINTS)

# halui pins a graph can drive in the HAL section's Run (no LinuxCNC): pin
# -> (UI action key, label). A rising edge presses that button in the UI,
# through its normal checks and confirmations.
UI_PINS = {
    "halui.program.run": ("play", "Play (run the program)"),
    "halui.program.pause": ("pause", "Pause"),
    "halui.program.resume": ("resume", "Resume"),
    "halui.program.stop": ("stop", "Stop"),
    "halui.home-all": ("home_all", "Home all"),
    "halui.machine.on": ("machine_on", "Machine on"),
    "halui.machine.off": ("machine_off", "Machine off"),
    "halui.estop.activate": ("estop", "E-stop"),
    "halui.estop.reset": ("estop_reset", "E-stop reset"),
    "halui.spindle.0.forward": ("spindle_fwd", "Spindle forward (M3)"),
    "halui.spindle.0.reverse": ("spindle_rev", "Spindle reverse (M4)"),
    "halui.spindle.0.stop": ("spindle_stop", "Spindle stop (M5)"),
    "halui.flood.on": ("flood_on", "Flood on (M8)"),
    "halui.flood.off": ("flood_off", "Flood off (M9)"),
    "halui.mist.on": ("mist_on", "Mist on (M7)"),
    "halui.mist.off": ("mist_off", "Mist off (M9)"),
}


def hint(key, axis=None):
    """The lines a button's tooltip gets for `key` ("" for an unknown key),
    one "label: text" per line."""
    lines = _HINTS.get(key)
    if not lines:
        return ""
    letter = (axis or "").strip()
    if letter and not (len(letter) == 1 and letter.isalpha()):
        raise ValueError(f"not an axis letter: {axis!r}")
    out = []
    for label, text in lines:
        if "{axis}" in text or "{AXIS}" in text:
            if not letter:
                continue
            text = text.replace("{axis}", letter.lower()).replace("{AXIS}", letter.upper())
        out.append(f"{label}: {text}")
    return "\n".join(out)


def with_hint(tooltip, key, axis=None):
    """`tooltip` with the hint for `key` under it."""
    extra = hint(key, axis)
    if not extra:
        return tooltip or ""
    return f"{tooltip}\n\n{extra}" if tooltip else extra

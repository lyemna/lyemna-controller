# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Turn the screen (the OS display) for the screen layout: upright for the
portrait kiosk, back to normal for landscape. No Qt, so it can be tested.

Settings > Interface > "Portrait: turn the screen" picks the side
(`PORTRAIT_TURNS`); `rotation_for()` gives the rotation a layout needs, or
None to leave the screen alone (the default: an install that never asked
for it is never turned).

How the screen is turned depends on the desktop session:

- X11 (this Pi, XFCE): `xrandr --output <out> --rotate <rotation>`. The
  touch panel does not follow xrandr on X11, so each direct-touch device
  (`xinput list --long`: "Touch mode: direct") is mapped to the output
  again with `xinput map-to-output`, which takes the new rotation. Without
  that, taps would land at the unturned position. A mouse is relative and
  needs nothing.
- Wayland (wlroots: labwc, wayfire): `wlr-randr --output <out>
  --transform <90|180|270|normal>`. The compositor maps touch to an output
  itself (labwc's rc.xml mapToOutput), so it follows.
- Anything else (Windows, macOS, no display): not supported; the operator
  turns the screen in the OS settings.

Security: the tools are run without a shell, only from the system
directories (not PATH, which a user could point elsewhere), with a time
limit; output names are checked against what the tool itself listed, and
touch devices are passed by their numeric id.
"""

import os
import re
import subprocess
import sys

# The rotations the controller uses, in xrandr's words: "left" turns the
# picture a quarter counterclockwise (the screen's top then sits on the
# left), "right" a quarter clockwise.
ROTATIONS = ("normal", "left", "right", "inverted")

# Settings > Interface: which way the screen is turned in the portrait
# (kiosk) layout. The key is what's saved.
PORTRAIT_TURNS = {
    "none": "Don't turn",
    "left": "Turn left",
    "right": "Turn right",
}
DEFAULT_PORTRAIT_TURN = "none"

# Seconds the operator has to keep a new orientation before it turns back
# (as the OS display settings do): a wrong side or a touch panel that no
# longer lines up can't leave the screen unusable.
KEEP_SECONDS = 15

_TOOL_DIRS = ("/usr/bin", "/usr/local/bin", "/bin")
_TIMEOUT_S = 5
_OUTPUT_NAME = re.compile(r"^[A-Za-z0-9_.:-]{1,32}$")
# wlr-randr's transform for each rotation (wl_output transforms turn the
# picture counterclockwise, like xrandr's "left").
_WLR_TRANSFORMS = {"normal": "normal", "left": "90", "inverted": "180", "right": "270"}
_WLR_ROTATIONS = {value: key for key, value in _WLR_TRANSFORMS.items()}

XINPUT_HINT = "sudo apt install xinput"


class DisplayError(Exception):
    """The screen can't be turned; the message is for the operator."""


def rotation_for(layout, turn):
    """The rotation `layout` ("landscape" / "kiosk" / "desktop") needs with the saved
    portrait `turn`, or None to leave the screen as it is."""
    if turn not in PORTRAIT_TURNS or turn == "none":
        return None
    return turn if layout == "kiosk" else "normal"


def session(environ=None, platform=None):
    """"x11", "wayland" or None (a session this module can't turn)."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    if not platform.startswith("linux"):
        return None
    kind = environ.get("XDG_SESSION_TYPE", "").lower()
    if environ.get("WAYLAND_DISPLAY") or kind == "wayland":
        return "wayland"
    if environ.get("DISPLAY") or kind == "x11":
        return "x11"
    return None


def _tool(name):
    for folder in _TOOL_DIRS:
        path = os.path.join(folder, name)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def _run(argv):
    """stdout of `argv`; DisplayError when it can't run or fails."""
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DisplayError(f"{os.path.basename(argv[0])} did not run: {exc}") from exc
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()
        detail = detail[-1] if detail else f"exit code {done.returncode}"
        raise DisplayError(f"{os.path.basename(argv[0])} failed: {detail[:200]}")
    return done.stdout


# -- parsing (pure, tested) ---------------------------------------------------

_XRANDR_OUTPUT = re.compile(
    r"^(?P<name>\S+) connected(?: primary)?"
    r"(?: \d+x\d+\+\d+\+\d+)?"
    r"(?: (?P<rotation>normal|left|right|inverted))?"
    r"(?: (?:X axis|Y axis|X and Y axis))?"
    r" \("
)


def parse_xrandr(text):
    """{output: rotation} for the connected outputs in `xrandr --query`.
    An output that is connected but off shows no rotation: normal."""
    outputs = {}
    for line in text.splitlines():
        match = _XRANDR_OUTPUT.match(line)
        if match and _OUTPUT_NAME.match(match["name"]):
            outputs[match["name"]] = match["rotation"] or "normal"
    return outputs


_XINPUT_DEVICE = re.compile(r"\bid=(\d+)\s+\[slave\s+pointer\b")


def parse_xinput_touch(text):
    """Ids of the direct-touch devices (touch screens) in `xinput list
    --long`. A touchpad reports "Touch mode: dependent" and is left out."""
    ids = []
    current = None
    for line in text.splitlines():
        if "id=" in line and "[" in line:
            match = _XINPUT_DEVICE.search(line)
            current = int(match[1]) if match else None
        elif current is not None and line.strip() == "Touch mode: direct":
            if current not in ids:
                ids.append(current)
    return ids


def parse_wlr_randr(text):
    """{output: rotation} for the enabled outputs in `wlr-randr`. A
    flipped transform is reported as None (not one this module sets)."""
    outputs = {}
    name, enabled, transform = None, True, "normal"

    def close():
        if name is not None and enabled:
            outputs[name] = _WLR_ROTATIONS.get(transform)

    for line in text.splitlines():
        if line and not line[0].isspace():
            close()
            first = line.split()[0]
            name = first if _OUTPUT_NAME.match(first) else None
            enabled, transform = True, "normal"
        elif name is not None:
            key, _, value = line.strip().partition(":")
            if key == "Enabled":
                enabled = value.strip() == "yes"
            elif key == "Transform":
                transform = value.strip()
    close()
    return outputs


_INPUT_DEVICES = "/proc/bus/input/devices"
# Bit numbers from linux/input-event-codes.h.
_INPUT_PROP_DIRECT = 1     # a touch screen (a touchpad is not "direct")
_EV_ABS = 3                # absolute axes


def parse_input_devices(text):
    """Names of the touch screens in /proc/bus/input/devices: devices with
    absolute axes whose touch lands where it's drawn (INPUT_PROP_DIRECT).
    Lets the controller warn about a missing xinput only when there is a
    touch screen to turn."""
    names = []
    for block in text.split("\n\n"):
        name, props, events = None, 0, 0
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line[len("N: Name="):].strip().strip('"')
            elif line.startswith("B: PROP="):
                props = _hex_bits(line)
            elif line.startswith("B: EV="):
                events = _hex_bits(line)
        if name and props & (1 << _INPUT_PROP_DIRECT) and events & (1 << _EV_ABS):
            names.append(name)
    return names


def _hex_bits(line):
    try:
        return int(line.partition("=")[2].split()[0], 16)
    except (ValueError, IndexError):
        return 0


def touch_screens():
    """Names of the connected touch screens ([] when unknown)."""
    try:
        with open(_INPUT_DEVICES, encoding="utf-8", errors="replace") as handle:
            return parse_input_devices(handle.read(1 << 20))
    except OSError:
        return []


# -- the screen -----------------------------------------------------------------


def _need(name):
    path = _tool(name)
    if path is None:
        raise DisplayError(f"the {name} tool is missing")
    return path


def outputs():
    """{output: rotation} of the connected screens; DisplayError when this
    session can't be turned."""
    kind = session()
    if kind == "x11":
        return parse_xrandr(_run([_need("xrandr"), "--query"]))
    if kind == "wayland":
        return parse_wlr_randr(_run([_need("wlr-randr")]))
    raise DisplayError("this system's screen can't be turned by the controller: "
                       "turn it in the system's display settings")


def pick_output(preferred, connected):
    """The output to turn: `preferred` (the window's screen, as Qt names
    it) when connected, else the only connected one."""
    if preferred in connected:
        return preferred
    if len(connected) == 1:
        return next(iter(connected))
    if not connected:
        raise DisplayError("no screen is connected")
    raise DisplayError(f"several screens are connected ({', '.join(sorted(connected))}) "
                       "and the controller's isn't one of them")


def set_rotation(output, rotation):
    """Turn `output` to `rotation`, and the touch screens with it on X11.
    Returns notes for the operator (a touch screen that couldn't follow);
    DisplayError when the screen itself wasn't turned."""
    if rotation not in ROTATIONS:
        raise ValueError(f"unknown rotation {rotation!r}")
    connected = outputs()
    if output not in connected:
        raise DisplayError(f"screen {output!r} is not connected")
    if session() == "wayland":
        _run([_need("wlr-randr"), "--output", output, "--transform", _WLR_TRANSFORMS[rotation]])
        return []
    _run([_need("xrandr"), "--output", output, "--rotate", rotation])
    return map_touch(output)


def map_touch(output):
    """Map every touch screen to `output` (X11), which takes its current
    rotation. Notes for the operator; never raises: the screen is already
    turned, and a mouse still works."""
    xinput = _tool("xinput")
    if xinput is None:
        if not touch_screens():
            return []      # nothing to turn: a mouse needs no mapping
        return [f"A touch screen does not turn with the picture: the xinput tool is "
                f"missing ({XINPUT_HINT}). A mouse works as usual."]
    notes = []
    try:
        devices = parse_xinput_touch(_run([xinput, "list", "--long"]))
    except DisplayError as exc:
        return [f"Touch screens not turned: {exc}"]
    for device in devices:
        try:
            _run([xinput, "map-to-output", str(device), output])
        except DisplayError as exc:
            notes.append(f"Touch device {device} not turned: {exc}")
    return notes

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The 3D views' camera feel (Settings > 3D View > Camera): orbit, pan and
zoom speed, and smooth motion (the view glides on after a drag and a wheel
zoom eases in). Shared by every 3D view: the machine view, ncCam's and a
plugin's (the CAD Kernel's Design view), all through
viewport3d.ModalInteractorStyle.

No Qt widgets here, so the maths can be tested without a screen, and this
module is never reloaded by a theme change: the views listening for a new
setting (add_listener) stay registered.
"""

import math
import weakref

from PySide6.QtCore import QSettings

from .radial_menu_config import APP, ORG

_GROUP = "camera"
SPEED_MIN, SPEED_MAX, SPEED_STEP = 25, 300, 25
GLIDE_MIN, GLIDE_MAX = 0, 100

DEFAULTS = {
    # Percent of the base speed: orbit 180 degrees across the view's
    # width, pan with the pointer, zoom as VTK's trackball (and 1.21 x per
    # wheel notch).
    "orbit_speed": 100,
    "pan_speed": 100,
    "zoom_speed": 100,
    # Smooth motion: glide after a drag, eased wheel zoom.
    "smooth": True,
    # How long the glide lasts, 0 - 100 % (0: stops at once).
    "glide": 40,
}

# Wheel: the log of the zoom per notch at 100 % (1.1 ** 2, VTK's default).
WHEEL_LOG_STEP = 2.0 * math.log(1.1)
# Drag zoom: VTK's trackball MotionFactor at 100 %.
DOLLY_MOTION_FACTOR = 10.0
# The eased wheel zoom reaches its target in about 3 x this (seconds).
WHEEL_EASE_SECONDS = 0.05
# A glide starts only from a drag still moving at release: the pointer's
# last move no older than this (seconds), its speed measured over the last
# VELOCITY_WINDOW seconds, and at least MIN_GLIDE_SPEED pixels a second.
RELEASE_MAX_AGE = 0.06
VELOCITY_WINDOW = 0.10
MIN_GLIDE_SPEED = 40.0
# The glide stops below this speed (pixels a second).
STOP_SPEED = 15.0
# A frame of the glide or the wheel ease (ms): about 60 a second; a slower
# render just makes fewer, longer steps (the motion is timed, not counted).
FRAME_MS = 16


def _clamp_int(value, low, high, default):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return min(high, max(low, number))


def _as_bool(value, default):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1", "yes", "on"):
            return True
        if text in ("false", "0", "no", "off"):
            return False
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def clean(values):
    """`values` checked: every key, each within its range (a bad or
    missing one takes its default). Settings files are input too."""
    values = values or {}
    out = {}
    for key in ("orbit_speed", "pan_speed", "zoom_speed"):
        out[key] = _clamp_int(values.get(key, DEFAULTS[key]), SPEED_MIN, SPEED_MAX, DEFAULTS[key])
    out["glide"] = _clamp_int(values.get("glide", DEFAULTS["glide"]), GLIDE_MIN, GLIDE_MAX, DEFAULTS["glide"])
    out["smooth"] = _as_bool(values.get("smooth", DEFAULTS["smooth"]), DEFAULTS["smooth"])
    return out


def load():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    raw = {key: settings.value(key, default) for key, default in DEFAULTS.items()}
    settings.endGroup()
    return clean(raw)


def save(values):
    """Save (checked) and tell the views. Returns what was saved."""
    values = clean(values)
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    for key, value in values.items():
        settings.setValue(key, value)
    settings.endGroup()
    _notify(values)
    return values


def reset():
    """Back to the defaults (saved, views told)."""
    return save(DEFAULTS)


# -- the views listening ------------------------------------------------------

_listeners = []     # weakref.WeakMethod / weakref.ref


def add_listener(callback):
    """`callback(values)` after each save. Held weakly: a view that goes
    away (a UI rebuild) drops out by itself."""
    try:
        ref = weakref.WeakMethod(callback)
    except TypeError:
        ref = weakref.ref(callback)
    _listeners.append(ref)


def _notify(values):
    alive = []
    for ref in _listeners:
        callback = ref()
        if callback is None:
            continue
        alive.append(ref)
        try:
            callback(dict(values))
        except RuntimeError:
            # Its Qt / VTK object was deleted under it: forget it.
            alive.pop()
    _listeners[:] = alive


# -- the maths ----------------------------------------------------------------

def factor(percent):
    return percent / 100.0


def orbit_degrees_per_pixel(view_width, orbit_speed):
    """180 degrees across the view's width at 100 %."""
    return 180.0 / max(view_width, 1) * factor(orbit_speed)


def wheel_zoom_log(notches, zoom_speed):
    """The log of the zoom for `notches` (+ in, - out)."""
    return notches * WHEEL_LOG_STEP * factor(zoom_speed)


def drag_zoom(dy, center_y, zoom_speed):
    """The zoom factor for a vertical drag of `dy` pixels (up zooms in),
    as VTK's trackball dolly at 100 %."""
    return 1.1 ** (DOLLY_MOTION_FACTOR * factor(zoom_speed) * dy / max(center_y, 1.0))


def glide_seconds(glide):
    """The glide's time constant: the speed falls to 37 % in this time.
    0 % no glide; 100 % about half a second."""
    if glide <= 0:
        return 0.0
    return 0.05 + 0.45 * glide / 100.0


def decay(speed, seconds, glide):
    """The glide's speed `seconds` later."""
    tau = glide_seconds(glide)
    if tau <= 0:
        return 0.0
    return speed * math.exp(-seconds / tau)


def ease_part(seconds):
    """The share of the wheel zoom still to come that is applied in a frame
    of `seconds`."""
    return 1.0 - math.exp(-seconds / WHEEL_EASE_SECONDS)


def release_velocity(samples, now):
    """The pointer's velocity (pixels a second, (vx, vy)) at release from
    the drag's recent `samples` [(time, dx, dy)], or None when it had
    stopped (no move in the last RELEASE_MAX_AGE) or was slow."""
    if not samples or now - samples[-1][0] > RELEASE_MAX_AGE:
        return None
    recent = [s for s in samples if now - s[0] <= VELOCITY_WINDOW]
    if len(recent) < 2:
        return None
    span = max(now - recent[0][0], 1e-3)
    # The first sample's move happened before the window opened.
    vx = sum(s[1] for s in recent[1:]) / span
    vy = sum(s[2] for s in recent[1:]) / span
    if math.hypot(vx, vy) < MIN_GLIDE_SPEED:
        return None
    return vx, vy

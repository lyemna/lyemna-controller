# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Design section's 3D view look, read by a plugin's Design view (the
CAD Kernel's), which follows a save at once (add_listener): the sketch
lines' colour, the dimensions' colour and text size and where the Model / Sketch toolbar goes
(Settings > Design > Viewport), and the colour of the panels floating over
the view (theme, gray, white or dark). That colour is the machine 3D
view's own (Settings > Theme > 3D View Panels): one choice for both views,
kept with the machine view's settings (viewport_globals/panel_look) and
told to the Design view by panel_look_changed().

Only names and numbers are kept here; the colours they stand for are in
theme.py (CAD_PANEL_LOOKS, CAD_DIMENSION_COLORS, CAD_SKETCH_COLORS), and this module
imports no theme, so it is never reloaded by a theme change and the
views listening stay registered (as camera_config).
"""

import weakref

from PySide6.QtCore import QSettings

from .radial_menu_config import APP, ORG

_GROUP = "design_view"
# The Panel Colour, shared with the machine 3D view (viewport_config's
# "viewport_globals" group; that module imports this one, so the key is
# named here instead).
_PANEL_LOOK_KEY = "viewport_globals/panel_look"

# The floating panels' colours: the theme's own, or a fixed gray / white
# / dark panel (theme.CAD_PANEL_LOOKS) for operators who find the theme's
# hard to read over the part (white on the dark themes, dark on White).
# The machine 3D view's Panel Colour (viewport_config) takes the same.
PANEL_LOOKS = (("theme", "Theme colour"), ("gray", "Gray"), ("white", "White"), ("dark", "Dark"))
# The dimensions' colour: keys of theme.CAD_DIMENSION_COLORS.
DIMENSION_COLORS = (("violet", "Violet"), ("sky", "Sky blue"), ("magenta", "Magenta"),
                    ("yellow", "Yellow"), ("white", "White"), ("dark", "Dark gray"))
# A sketch's lines: keys of theme.CAD_SKETCH_COLORS.
SKETCH_COLORS = (("auto", "Automatic"), ("white", "White (bright)"), ("soft", "Soft white"),
                 ("gray", "Gray"), ("yellow", "Yellow"),
                 ("sky", "Sky blue"), ("dark", "Dark gray"), ("theme", "Theme colour"))
# Their thickness, px, in half pixels.
SKETCH_PX_MIN, SKETCH_PX_MAX = 1.0, 5.0
TEXT_PX_MIN, TEXT_PX_MAX = 10, 28
# The Model / Sketch toolbar (Select, Line, ... Constraint): under the 3D
# view (as the Spindle / Feed panel is in other sections) or above it.
TOOLBAR_PLACES = (("bottom", "Bottom of the 3D view"), ("top", "Top of the 3D view"))
# The properties panel (a sketch's options, a feature's values, the
# dimension popup) floating over the view: the theme's colours (default:
# it reads as part of the app) or white. The buttons over the view keep
# Settings > Theme > 3D View Panels.
PROPERTIES_LOOKS = (("theme", "Theme colour"), ("white", "White"))

DEFAULTS = {
    "panel_look": "white",         # the machine view's default (viewport_config)
    "sketch_color": "auto",
    "sketch_line_px": 1.5,
    "dimension_color": "violet",
    "dimension_text_px": 15,
    "toolbar_place": "bottom",
    "properties_look": "theme",
}


def _choice(value, choices, default):
    keys = [key for key, _label in choices]
    return value if isinstance(value, str) and value in keys else default


def _clamp_int(value, low, high, default):
    if isinstance(value, bool):
        return default
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return default
    return min(high, max(low, number))


def _clamp_half(value, low, high, default):
    """A number within low..high, rounded to a half."""
    if isinstance(value, bool):
        return default
    try:
        return min(high, max(low, round(float(value) * 2) / 2))
    except (TypeError, ValueError, OverflowError):
        return default


def clean(values):
    """`values` checked: every key, each a known choice or within its range
    (a bad or missing one takes its default). Settings files are input too."""
    values = values if isinstance(values, dict) else {}
    return {
        "panel_look": _choice(values.get("panel_look"), PANEL_LOOKS, DEFAULTS["panel_look"]),
        "sketch_color": _choice(values.get("sketch_color"), SKETCH_COLORS, DEFAULTS["sketch_color"]),
        "sketch_line_px": _clamp_half(values.get("sketch_line_px"), SKETCH_PX_MIN, SKETCH_PX_MAX,
                                      DEFAULTS["sketch_line_px"]),
        "dimension_color": _choice(values.get("dimension_color"), DIMENSION_COLORS, DEFAULTS["dimension_color"]),
        "dimension_text_px": _clamp_int(values.get("dimension_text_px", DEFAULTS["dimension_text_px"]),
                                        TEXT_PX_MIN, TEXT_PX_MAX, DEFAULTS["dimension_text_px"]),
        "toolbar_place": _choice(values.get("toolbar_place"), TOOLBAR_PLACES, DEFAULTS["toolbar_place"]),
        "properties_look": _choice(values.get("properties_look"), PROPERTIES_LOOKS, DEFAULTS["properties_look"]),
    }


def load():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    raw = {key: settings.value(key, default) for key, default in DEFAULTS.items() if key != "panel_look"}
    settings.endGroup()
    raw["panel_look"] = settings.value(_PANEL_LOOK_KEY, DEFAULTS["panel_look"])
    return clean(raw)


def save(values):
    """Save (checked) and tell the views. Returns the values now in force.
    The Panel Colour isn't saved here: it is Settings > Theme's
    (panel_look_changed)."""
    values = clean(values)
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    for key, value in values.items():
        if key != "panel_look":
            settings.setValue(key, value)
    settings.endGroup()
    values = load()
    _notify(values)
    return values


def panel_look_changed():
    """The shared Panel Colour was saved (Settings > Theme): tell the
    Design views, which restyle their panels."""
    _notify(load())


def reset():
    """Back to the defaults (saved, views told); the Panel Colour stays
    (Settings > Theme's)."""
    return save(DEFAULTS)


# -- the views listening ------------------------------------------------------

_listeners = []     # weakref.WeakMethod / weakref.ref


def add_listener(callback):
    """`callback(values)` after each save. Held weakly: a view that goes
    away (a UI rebuild, the plugin turned off) drops out by itself."""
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
            # Its Qt object was deleted under it: forget it.
            alive.pop()
    _listeners[:] = alive

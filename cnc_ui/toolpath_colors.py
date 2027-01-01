# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The 3D views' path colours the operator picked (Settings > 3D View >
Colors), saved per interface theme in QSettings: a colour picked on the
dark Blue theme would be lost on White, and the other way round.

theme.py reads them when it is imported (and again on every UI rebuild,
which reloads it), so every widget still takes its colours from theme.py.
A key that isn't saved, or holds anything but #rrggbb, uses the theme's
default."""

import re

from PySide6.QtCore import QSettings

from .radial_menu_config import APP, ORG

# (key, label) in the order the Settings page lists them.
KEYS = (
    ("feed", "Feed (G1, G2 / G3)"),
    ("rapid", "Rapid (G0)"),
    ("plunge", "Plunge (Z only)"),
    ("finished", "Already run"),
    ("selected_line", "Selected line"),
    ("out_of_bounds", "Out of travel / in a zone"),
    ("tool_change", "Tool change trace"),
    ("tls", "TLS trace"),
    ("jog", "Jog trace"),
)
# Rack slots 1-8 (slot 9 takes slot 1's again): the SLOT box of a tool the
# program uses, and that tool's cutting moves. Must match
# theme.SLOT_COLOR_COUNT (tests/test_toolpath_colors.py checks it).
SLOT_KEYS = tuple((f"slot_{n}", f"Slot {n}") for n in range(1, 9))
KEYS = KEYS + SLOT_KEYS
_KEY_NAMES = frozenset(key for key, _label in KEYS)
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_GROUP = "toolpath_colors"


def is_color(value):
    return isinstance(value, str) and bool(_HEX.match(value))


def _group(theme_name):
    # Theme names are fixed (theme.PALETTES); anything else is refused so
    # no other settings group can be reached through it.
    if not isinstance(theme_name, str) or not re.fullmatch(r"[A-Za-z ]{1,32}", theme_name):
        raise ValueError(f"bad theme name: {theme_name!r}")
    return f"{_GROUP}/{theme_name.replace(' ', '_')}"


def load(theme_name):
    """{key: "#rrggbb"} the operator saved for `theme_name` (valid ones only)."""
    settings = QSettings(ORG, APP)
    settings.beginGroup(_group(theme_name))
    saved = {}
    for key in _KEY_NAMES:
        value = settings.value(key, None)
        if is_color(value):
            saved[key] = value.lower()
    settings.endGroup()
    return saved


def save(theme_name, colors):
    """Save `colors` ({key: "#rrggbb" or None}) for `theme_name`; None (or
    a key left out) goes back to the default. Raises ValueError on an
    unknown key or a bad colour, before anything is written."""
    for key, value in colors.items():
        if key not in _KEY_NAMES:
            raise ValueError(f"unknown path colour: {key!r}")
        if value is not None and not is_color(value):
            raise ValueError(f"not a #rrggbb colour: {value!r}")
    settings = QSettings(ORG, APP)
    settings.beginGroup(_group(theme_name))
    settings.remove("")
    for key, value in colors.items():
        if value is not None:
            settings.setValue(key, value.lower())
    settings.endGroup()

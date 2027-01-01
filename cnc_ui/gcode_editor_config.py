# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""QSettings-backed configuration for the G-code editor (Program tab).

Covers font family/size and the syntax highlighting palette. A settings
page to edit these through the UI is a separate follow-up; this module is
usable standalone in the meantime; the editor falls back to
gcode_editor.DEFAULT_SYNTAX_THEME and a default monospace font when
nothing has been saved yet.
"""

from PySide6.QtCore import QSettings

from .radial_menu_config import ORG, APP
from .widgets.gcode_editor import DEFAULT_SYNTAX_THEME

DEFAULT_FONT_FAMILY = "Consolas"
DEFAULT_FONT_SIZE = 10

# Text zoom of the Program page's viewer / editor, in percent of the font
# size above. Each view keeps its own ("viewer", "editor").
ZOOM_MIN = 50
ZOOM_MAX = 250
ZOOM_STEP = 10
ZOOM_DEFAULT = 100
# "help": the Help page's Manual and G-code text (one size for both).
ZOOM_VIEWS = ("viewer", "editor", "help")


def clamp_zoom(value):
    """A stored or typed zoom as an int in ZOOM_MIN..ZOOM_MAX; anything
    unreadable (a hand-edited settings file) is the default."""
    try:
        value = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return ZOOM_DEFAULT
    return max(ZOOM_MIN, min(ZOOM_MAX, value))


def load_zoom(view):
    if view not in ZOOM_VIEWS:
        raise ValueError(f"unknown zoom view: {view!r}")
    settings = QSettings(ORG, APP)
    return clamp_zoom(settings.value(f"gcode_editor/zoom_{view}", ZOOM_DEFAULT))


def save_zoom(view, percent):
    if view not in ZOOM_VIEWS:
        raise ValueError(f"unknown zoom view: {view!r}")
    QSettings(ORG, APP).setValue(f"gcode_editor/zoom_{view}", clamp_zoom(percent))


def load_editor_settings():
    settings = QSettings(ORG, APP)
    settings.beginGroup("gcode_editor")
    font_family = settings.value("font_family", DEFAULT_FONT_FAMILY)
    font_size = int(settings.value("font_size", DEFAULT_FONT_SIZE))

    theme = dict(DEFAULT_SYNTAX_THEME)
    settings.beginGroup("syntax_theme")
    for category in DEFAULT_SYNTAX_THEME:
        theme[category] = settings.value(category, DEFAULT_SYNTAX_THEME[category])
    settings.endGroup()
    settings.endGroup()

    return {"font_family": font_family, "font_size": font_size, "syntax_theme": theme}


def save_editor_settings(font_family, font_size, syntax_theme):
    settings = QSettings(ORG, APP)
    settings.beginGroup("gcode_editor")
    settings.setValue("font_family", font_family)
    settings.setValue("font_size", font_size)
    settings.beginGroup("syntax_theme")
    for category, color in syntax_theme.items():
        settings.setValue(category, color)
    settings.endGroup()
    settings.endGroup()


def reset_editor_settings():
    settings = QSettings(ORG, APP)
    settings.beginGroup("gcode_editor")
    settings.remove("")
    settings.endGroup()
    return {
        "font_family": DEFAULT_FONT_FAMILY,
        "font_size": DEFAULT_FONT_SIZE,
        "syntax_theme": dict(DEFAULT_SYNTAX_THEME),
    }

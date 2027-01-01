# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""QSettings-backed interface settings (Settings > Interface): the
app-wide scrollbar width, applied through the application stylesheet,
and the Qt palette of the interface theme (Settings > Theme) for the
widgets that set no colours of their own.
"""

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QProxyStyle

from .display_rotation import DEFAULT_PORTRAIT_TURN, PORTRAIT_TURNS
from .radial_menu_config import APP, ORG
from .theme import (
    ACCENT,
    ACCENT_TEXT,
    APP_BG,
    BUTTON_BG,
    DEFAULT_SCROLLBAR_WIDTH,
    DISABLED_TEXT,
    PANEL_BG,
    TEXT_COLOR,
    TEXT_MUTED,
    TOOLTIP_STYLE,
    scrollbar_style,
)

SCROLLBAR_WIDTH_MIN = 6
SCROLLBAR_WIDTH_MAX = 40

_GROUP = "interface"


def clamp_scrollbar_width(value):
    """`value` as a whole px width within the allowed range; the default
    for anything that isn't a finite number (e.g. a hand-edited file)."""
    try:
        width = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_SCROLLBAR_WIDTH
    return max(SCROLLBAR_WIDTH_MIN, min(SCROLLBAR_WIDTH_MAX, width))


def load_scrollbar_width():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("scrollbar_width", DEFAULT_SCROLLBAR_WIDTH)
    settings.endGroup()
    return clamp_scrollbar_width(value)


def save_scrollbar_width(width):
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("scrollbar_width", clamp_scrollbar_width(width))
    settings.endGroup()


# The on-screen keyboard: "shown" (always there, its own button hides it),
# "typing" (hidden; it comes up when a field to write in is tapped, and
# goes when the field is left) or "off" (a physical keyboard is plugged
# in: no on-screen keyboard and no button for it). "off" by default: the
# controllers are set up with a real keyboard, and the pages get the
# room; a touch-only screen picks "shown" or "typing". The key is what's
# saved.
KEYBOARD_MODES = {
    "shown": "Always shown",
    "typing": "When typing",
    "off": "Off (I have a keyboard)",
}
DEFAULT_KEYBOARD_MODE = "off"


def load_keyboard_mode():
    """The saved mode's key; the default for a missing or unknown one."""
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("keyboard_mode")
    legacy = settings.value("has_keyboard", False)
    settings.endGroup()
    if isinstance(value, str) and value in KEYBOARD_MODES:
        return value
    # Before the modes: "I have a keyboard" ticked. QSettings' INI backend
    # reads a bool back as the string "true".
    if isinstance(legacy, str):
        legacy = legacy.strip().lower() in ("true", "1", "yes")
    return "off" if legacy is True else DEFAULT_KEYBOARD_MODE


def save_keyboard_mode(key):
    if key not in KEYBOARD_MODES:
        raise ValueError(f"unknown keyboard mode: {key!r}")
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("keyboard_mode", key)
    settings.remove("has_keyboard")
    settings.endGroup()


# The pages column's width in the landscape layout when the keyboard mode
# is "off": then a slider between the 3D view and the pages sets it. With
# the on-screen keyboard it stays PAGES_WIDTH_DEFAULT, the keyboard's
# width: its keys don't shrink, it needs about 810 px. The minimum is the
# narrowest the Machine page fits (550 px); Zones with the jog needs 570
# and the other pages crowd there.
PAGES_WIDTH_MIN = 550
PAGES_WIDTH_MAX = 1400
PAGES_WIDTH_DEFAULT = 850
# Until the slider sets a width the column starts at its minimum, so the
# 3D view gets the room. All pages share one width (the
# column doesn't jump from page to page); only Design has its own: its
# plugin 3D panel (the CAD Kernel's Browser) goes down to
# DESIGN_PAGES_WIDTH_MIN, its 2D values still need PAGES_WIDTH_MIN
# (main_window._pages_min_width).
DESIGN_PAGES_WIDTH_MIN = 360
PAGES_WIDTH_START = PAGES_WIDTH_MIN
DESIGN_PAGES_WIDTH_START = DESIGN_PAGES_WIDTH_MIN
# Not "pages_width_design" any more: a button of the CAD Kernel's Claude tab
# kept the column at 550 px, so the widths saved there weren't chosen.
_WIDTH_KEYS = {None: "pages_width", "Design": "pages_width_design_panel"}


def clamp_pages_width(value, minimum=PAGES_WIDTH_MIN):
    """`value` as a whole px width within the allowed range; `minimum` for
    anything that isn't a finite number (e.g. a hand-edited file)."""
    try:
        width = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return minimum
    return max(minimum, min(PAGES_WIDTH_MAX, width))


def section_min_width(section):
    """How narrow the pages column may be for `section`."""
    return DESIGN_PAGES_WIDTH_MIN if section == "Design" else PAGES_WIDTH_MIN


def _width_key(section):
    """Design's own width, or the one every other page shares."""
    return _WIDTH_KEYS.get(section, _WIDTH_KEYS[None])


def load_pages_width(section=None):
    """The pages column's saved width (Design's own, or the other pages'
    shared one); the start width until the slider sets one (main_window
    keeps the column wide enough for what the page shows)."""
    minimum = section_min_width(section)
    start = DESIGN_PAGES_WIDTH_START if section == "Design" else PAGES_WIDTH_START
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value(_width_key(section), start)
    settings.endGroup()
    return clamp_pages_width(value, minimum)


def save_pages_width(width, section=None):
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue(_width_key(section), clamp_pages_width(width, section_min_width(section)))
    settings.endGroup()



# Screen layout: "landscape" (sidebar, 3D view and pages side by side, for
# a wide touch screen), "kiosk" (everything stacked top to bottom, for a
# screen turned upright) or "desktop" (landscape's arrangement, the whole
# UI smaller for a mouse, no on-screen keyboard; ui_density.py: its size
# applies at the next start). The key is what's saved.
LAYOUTS = {
    "landscape": "Landscape",
    "kiosk": "Portrait (kiosk)",
    "desktop": "Desktop (mouse)",
}
DEFAULT_LAYOUT = "landscape"


def load_layout():
    """The saved layout's key; the default for a missing or unknown one."""
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("layout", DEFAULT_LAYOUT)
    settings.endGroup()
    return value if isinstance(value, str) and value in LAYOUTS else DEFAULT_LAYOUT


def effective_keyboard_mode(layout, mode):
    """The on-screen keyboard mode the window uses: Desktop has a real
    keyboard and mouse, so none there whatever the saved mode (which is
    kept for the touch layouts)."""
    return "off" if layout == "desktop" else mode


# UI zoom (Ctrl + / Ctrl - / Ctrl 0, Settings > Interface), in percent of
# the layout's own size: Qt's scale for the run is zoom x the layout's
# (ui_density.configure_environment), so it applies at the next start.
# Below 60 % the screen is mostly text the floor holds at 11 px; above
# 150 % the pages stop fitting a 1080 px tall screen.
ZOOM_MIN = 60
ZOOM_MAX = 150
ZOOM_STEP = 10
DEFAULT_ZOOM = 100


def clamp_zoom(value):
    """`value` as a whole step of ZOOM_STEP within ZOOM_MIN..ZOOM_MAX; the
    default for anything that isn't a finite number (a hand-edited file)."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_ZOOM
    if number != number or number in (float("inf"), float("-inf")):
        return DEFAULT_ZOOM
    stepped = int(round(number / ZOOM_STEP)) * ZOOM_STEP
    return max(ZOOM_MIN, min(ZOOM_MAX, stepped))


def load_zoom():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("zoom", DEFAULT_ZOOM)
    settings.endGroup()
    return clamp_zoom(value)


def save_zoom(percent):
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("zoom", clamp_zoom(percent))
    settings.endGroup()


def is_desktop():
    """The saved layout is Desktop (mouse): its own look for some
    controls (icon-only 3D view buttons, ...). Widgets read it when built;
    the UI is rebuilt when the layout changes."""
    return load_layout() == "desktop"


def save_layout(key):
    if key not in LAYOUTS:
        raise ValueError(f"unknown layout: {key!r}")
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("layout", key)
    settings.endGroup()


# The page buttons (sidebar) at start: shown or hidden (the top bar's menu
# button still shows / hides them for the session). Saved as "shown" /
# "hidden"; anything else is shown, so a bad value never hides the way to
# Settings.
SIDEBAR_AT_START = {"shown": "Shown", "hidden": "Hidden"}
DEFAULT_SIDEBAR_AT_START = "shown"


def load_sidebar_at_start():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("sidebar_at_start", DEFAULT_SIDEBAR_AT_START)
    settings.endGroup()
    return value if value in SIDEBAR_AT_START else DEFAULT_SIDEBAR_AT_START


def save_sidebar_at_start(key):
    if key not in SIDEBAR_AT_START:
        raise ValueError(f"unknown sidebar choice: {key!r}")
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("sidebar_at_start", key)
    settings.endGroup()


# The HAL editor switch (the HAL section; hal_access.py): off by default,
# and only offered when the machine's ini has [DISPLAY] HAL_EDITOR = YES.
# Saved as "on" / "off", not a bool: QSettings' INI backend reads a bool
# back as a string, and only an exact "on" may open the editor.
def load_hal_editor():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("hal_editor", "off")
    settings.endGroup()
    return value == "on"


def save_hal_editor(on):
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("hal_editor", "on" if on is True else "off")
    settings.endGroup()


# Developer mode: tools for trying the controller (HAL section ›
# Examples: open an example, load it into the running HAL). Off by
# default; "on" / "off" as hal_editor.
def load_developer_mode():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("developer_mode", "off")
    settings.endGroup()
    return value == "on"


def save_developer_mode(on):
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("developer_mode", "on" if on is True else "off")
    settings.endGroup()


# HAL section › HAL commands: the halcmd line each button and menu entry
# stands for, in its tooltip. Off by default; "on" / "off" as hal_editor.
def load_hal_commands():
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("hal_commands", "off")
    settings.endGroup()
    return value == "on"


def save_hal_commands(on):
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("hal_commands", "on" if on is True else "off")
    settings.endGroup()


def load_hal_text_panel():
    """The HAL section's HAL text panel (left of the graph): shown or not."""
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("hal_text_panel", "off")
    settings.endGroup()
    return value == "on"


def save_hal_text_panel(on):
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("hal_text_panel", "on" if on is True else "off")
    settings.endGroup()


def load_portrait_turn():
    """Which way the screen is turned in the portrait layout (a key of
    display_rotation.PORTRAIT_TURNS); the default ("none": the screen is
    left alone) for a missing or unknown one."""
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("portrait_turn", DEFAULT_PORTRAIT_TURN)
    settings.endGroup()
    return value if isinstance(value, str) and value in PORTRAIT_TURNS else DEFAULT_PORTRAIT_TURN


def save_portrait_turn(key):
    if key not in PORTRAIT_TURNS:
        raise ValueError(f"unknown screen turn: {key!r}")
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("portrait_turn", key)
    settings.endGroup()


# The 3D views' mouse buttons: what each one drags. Three presets, as in
# the usual CAD/CAM habits; the key is what's saved.
MOUSE_PRESETS = {
    "middle_orbit": {"middle": "orbit", "left": "pan", "right": "zoom"},
    "middle_zoom": {"middle": "zoom", "left": "orbit", "right": "pan"},
    "middle_pan": {"middle": "pan", "left": "orbit", "right": "zoom"},
}
# The 3D view's behaviour before this setting existed.
DEFAULT_MOUSE_PRESET = "middle_pan"


def load_mouse_preset():
    """The saved preset's key; the default for a missing or unknown one."""
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    value = settings.value("mouse_buttons", DEFAULT_MOUSE_PRESET)
    settings.endGroup()
    return value if isinstance(value, str) and value in MOUSE_PRESETS else DEFAULT_MOUSE_PRESET


def save_mouse_preset(key):
    if key not in MOUSE_PRESETS:
        raise ValueError(f"unknown mouse preset: {key!r}")
    settings = QSettings(ORG, APP)
    settings.beginGroup(_GROUP)
    settings.setValue("mouse_buttons", key)
    settings.endGroup()


def mouse_buttons(key=None):
    """{button: action} for preset `key` (the saved one when None)."""
    return dict(MOUSE_PRESETS[key or load_mouse_preset()])


def app_stylesheet(width=None):
    if width is None:
        width = load_scrollbar_width()
    return TOOLTIP_STYLE + scrollbar_style(clamp_scrollbar_width(width))


class _NoSpinButtonsStyle(QProxyStyle):
    """Number fields without their up / down arrows, everywhere: too small
    to tap, and the value is typed (on-screen or real keyboard). Each spin
    box is set as Qt polishes it, so fields made later (dialogs, plugins)
    are covered too.

    A style, not an event filter on the application: a Python app filter
    sees every event of the app, about 100 000 while the UI is built, which
    doubled the build's time on the Pi. polish() is called once per widget
    style change. The base style is the one the app had (by name: a proxy
    owns its base, and the app owns its own style)."""

    def polish(self, target):
        if isinstance(target, QAbstractSpinBox):
            target.setButtonSymbols(QAbstractSpinBox.NoButtons)
        return super().polish(target)


def hide_spin_buttons(app=None):
    """Install _NoSpinButtonsStyle on the application, once. Kept on the
    app, not in this module, which a theme change reloads. Before the app
    palette and stylesheet (main.py): a new style brings its own palette."""
    app = app or QApplication.instance()
    if app is None or getattr(app, "_lyemna_no_spin_buttons", None) is not None:
        return
    style = _NoSpinButtonsStyle(app.style().name())
    app.setStyle(style)
    app._lyemna_no_spin_buttons = style


def apply_to_app(width=None):
    """Re-install the app stylesheet with `width` (the saved width when
    None). Keeps the app font: a new app stylesheet drops it (see main.py)."""
    app = QApplication.instance()
    if app is None:
        return
    font = app.font()
    app.setStyleSheet(app_stylesheet(width))
    app.setFont(font)


def app_palette():
    """The interface theme as a QPalette. Without it, a widget with no
    stylesheet colours takes the desktop's palette (qt6ct), which may be
    dark under the White theme or light under Dark Blue."""
    palette = QPalette()
    roles = {
        QPalette.Window: APP_BG,
        QPalette.WindowText: TEXT_COLOR,
        QPalette.Base: PANEL_BG,
        QPalette.AlternateBase: BUTTON_BG,
        QPalette.Text: TEXT_COLOR,
        QPalette.Button: BUTTON_BG,
        QPalette.ButtonText: TEXT_COLOR,
        QPalette.ToolTipBase: PANEL_BG,
        QPalette.ToolTipText: TEXT_COLOR,
        QPalette.PlaceholderText: TEXT_MUTED,
        QPalette.Highlight: ACCENT,
        QPalette.HighlightedText: ACCENT_TEXT,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(DISABLED_TEXT))
    return palette


def apply_palette(app):
    app.setPalette(app_palette())

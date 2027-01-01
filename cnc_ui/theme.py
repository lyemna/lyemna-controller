# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Shared style constants for the CNC UI.

Every colour comes from the interface theme picked in Settings > Theme
(a Palette below). Widgets import these constants when their module is
imported; a new theme re-imports this module and its dependents and
rebuilds the UI (theme_reload.py, CncMainWindow.apply_ui_theme). The semantic colours (axes, Play/Pause/Stop, toolpath move
types, work offsets) stay the same in every theme so operators read the
machine the same way whatever the look.
"""

import os
from dataclasses import dataclass, field

from PySide6.QtCore import QSettings

from .radial_menu_config import APP, ORG


@dataclass(frozen=True)
class Palette:
    name: str
    app_bg: str
    panel_bg: str
    button_bg: str
    button_hover: str
    button_pressed: str
    text: str
    text_strong: str        # emphasis on a neutral background (selected tab, hover)
    text_muted: str         # line numbers, hints
    accent_text: str        # text on ACCENT (selected list rows, menus)
    colored_text: str       # text on the coloured buttons (Play, Stop, checked toggles)
    border: str
    accent: str
    accent_hover: str
    disabled_bg: str
    disabled_text: str
    disabled_border: str
    faint_text: str         # disabled text on a key/slot that is already dim
    status_low: str
    status_dot_idle: str
    status_dot_disabled: str
    section_header_bg: str
    section_header_text: str
    close_bg: str
    close_hover: str
    scrollbar_handle: str
    scrollbar_handle_hover: str
    alternate_row: str
    icon: str               # foreground of the line icons in cnc_ui/icons
    home_marker: str
    probe_part_fill: str
    probe_part_edge: str
    # 3D view: the grid colours are blended over app_bg (see viewport3d.py).
    grid_minor: str
    grid_major: str
    grid_text: str
    toolpath_feed: str
    toolpath_finished: str
    # The Program page's selected line, drawn thick over the path: it must
    # stand out from toolpath_feed (white in the dark themes, near-black
    # in White) and from the rapid / plunge / tool change colours.
    toolpath_selected_line: str
    # ncCam's 3D view: a radial gradient from this, in the centre where the
    # part sits, out to app_bg in the corners (nccam_view.py).
    nccam_bg_center: str
    syntax: dict = field(default_factory=dict)  # G-code editor, by category
    # The top bar's Lyemna chip: its colour, the name's, and the head
    # logo's inside (fill) and lines (ink).
    brand_bg: str = "#e4e7ec"
    brand_text: str = "#0f1027"
    logo_fill: str = "#0f1027"
    logo_ink: str = "#e4e7ec"


_DARK_BLUE_SYNTAX = {
    "g_code": "#4fa3ff", "word": "#6fcf7f", "m_code": "#e8679b", "feed": "#f2c94c",
    "speed": "#b392f0", "tool": "#ff9f43", "line_number": "#7f8aa3",
    "comment": "#7f8aa3", "number": "#d7deef",
}
# Darker, more saturated variants: the dark theme's pastels wash out on white.
_WHITE_SYNTAX = {
    "g_code": "#1f63c4", "word": "#2e7d3e", "m_code": "#c2185b", "feed": "#9a6b00",
    "speed": "#6f42c1", "tool": "#c45200", "line_number": "#7a8499",
    "comment": "#7a8499", "number": "#2a3448",
}

PALETTES = {
    palette.name: palette for palette in (
        # The controller's original look; the icon files are drawn in it.
        Palette(
            "Dark Blue",
            app_bg="#0c1220", panel_bg="#101827", button_bg="#1b2333",
            button_hover="#26314a", button_pressed="#313e5c",
            text="#cfd6e4", text_strong="white", text_muted="#7f8aa3",
            accent_text="white", colored_text="#cfd6e4",
            border="#2c374d", accent="#3d7fb0", accent_hover="#4d95cc",
            disabled_bg="#161d2c", disabled_text="#5b6478", disabled_border="#232c3f",
            faint_text="#3b4458", status_low="#6fc3ff",
            status_dot_idle="#5b6478", status_dot_disabled="#374254",
            section_header_bg="#e8ecf3", section_header_text="#1b2333",
            close_bg="#e8ecf3", close_hover="#d7deef",
            scrollbar_handle="#3a4660", scrollbar_handle_hover="#4b5a78",
            alternate_row="#162034", icon="#e6edf8", home_marker="#8a93a6",
            probe_part_fill="#3a4660", probe_part_edge="#6b7a99",
            grid_minor="#333b4d", grid_major="#6b7385", grid_text="#737a8c",
            toolpath_feed="#f5f5f5", toolpath_finished="#464E72",
            toolpath_selected_line="#02d133",
            nccam_bg_center="#24304a",
            syntax=_DARK_BLUE_SYNTAX,
            # A light chip, the head filled dark blue, its lines light.
            brand_bg="#e4e7ec", brand_text="#0c1220", logo_fill="#0c1220", logo_ink="#e4e7ec",
        ),
        # Indigo-navy with a steel-blue accent and blue-tinted borders.
        Palette(
            "Blue",
            app_bg="#0f1027", panel_bg="#0e162e", button_bg="#111a33",
            button_hover="#1a2744", button_pressed="#22335a",
            text="#d1d5dc", text_strong="white", text_muted="#99a1af",
            accent_text="white", colored_text="white",
            border="#16304f", accent="#538297", accent_hover="#6596ab",
            disabled_bg="#111a30", disabled_text="#4a5565", disabled_border="#1a2338",
            faint_text="#2e3850", status_low="#6fc3ff",
            status_dot_idle="#4a5565", status_dot_disabled="#2e3850",
            section_header_bg="#e5e7eb", section_header_text="#0f1027",
            close_bg="#e5e7eb", close_hover="#d1d5dc",
            scrollbar_handle="#1f3352", scrollbar_handle_hover="#2a4468",
            alternate_row="#111b34", icon="#e5e7eb", home_marker="#8a93a6",
            probe_part_fill="#1f3352", probe_part_edge="#4f6a8a",
            grid_minor="#2a3550", grid_major="#5d6880", grid_text="#6b7590",
            toolpath_feed="#f5f5f5", toolpath_finished="#3e4670",
            toolpath_selected_line="#02d133",
            nccam_bg_center="#262c55",
            syntax=_DARK_BLUE_SYNTAX,
            brand_bg="#e4e7ec", brand_text="#0f1027", logo_fill="#0f1027", logo_ink="#e4e7ec",
        ),
        Palette(
            "White",
            app_bg="#eef2f7", panel_bg="#ffffff", button_bg="#e4e9f1",
            button_hover="#d5dde9", button_pressed="#c4cfdf",
            text="#1f2a3d", text_strong="#0b1220", text_muted="#6b7488",
            accent_text="white", colored_text="white",
            border="#c3ccda", accent="#2f72a8", accent_hover="#3d85bf",
            disabled_bg="#eceff4", disabled_text="#8590a4", disabled_border="#d8dee8",
            faint_text="#c0c7d3", status_low="#1b84c9",
            status_dot_idle="#9aa3b5", status_dot_disabled="#d3d9e2",
            # The opposite of the panels, as in Dark Blue: a dark strip on white.
            section_header_bg="#24324d", section_header_text="#ffffff",
            # Dark, like the header strip: close.svg's cross is drawn in app_bg.
            close_bg="#24324d", close_hover="#33445f",
            scrollbar_handle="#b8c2d3", scrollbar_handle_hover="#9aa6bb",
            alternate_row="#f3f6fa", icon="#2a3448", home_marker="#6b7488",
            probe_part_fill="#c8d1df", probe_part_edge="#7a879e",
            grid_minor="#8a94a8", grid_major="#4f5a70", grid_text="#6b7488",
            toolpath_feed="#1f2937", toolpath_finished="#b9c1d6",
            toolpath_selected_line="#02d133",
            nccam_bg_center="#ffffff",
            syntax=_WHITE_SYNTAX,
            # The light theme: the head filled white, its lines dark.
            brand_bg="#e4e7ec", brand_text="#1f2a3d", logo_fill="#ffffff", logo_ink="#1f2a3d",
        ),
    )
}
DEFAULT_UI_THEME = "Blue"
_SETTINGS_KEY = "interface/ui_theme"
# Overrides the saved choice for one run, e.g. for screenshots of a theme.
_ENV_OVERRIDE = "LYEMNA_UI_THEME"


def load_ui_theme_name():
    """The saved interface theme; the default for an unknown or missing
    value (a hand-edited or older settings file)."""
    name = QSettings(ORG, APP).value(_SETTINGS_KEY, DEFAULT_UI_THEME)
    return name if isinstance(name, str) and name in PALETTES else DEFAULT_UI_THEME


def save_ui_theme_name(name):
    if name not in PALETTES:
        raise ValueError(f"unknown interface theme: {name!r}")
    QSettings(ORG, APP).setValue(_SETTINGS_KEY, name)


def _active_palette():
    name = os.environ.get(_ENV_OVERRIDE, "")
    if name not in PALETTES:
        name = load_ui_theme_name()
    return PALETTES[name]


PALETTE = _active_palette()
ACTIVE_UI_THEME = PALETTE.name

APP_BG = PALETTE.app_bg
BRAND_BG = PALETTE.brand_bg
BRAND_TEXT = PALETTE.brand_text
LOGO_FILL = PALETTE.logo_fill
LOGO_INK = PALETTE.logo_ink
# A light button over a dark view (the Nodes graph's Quit Nodes): the
# brand chip's colours.
QUIT_BUTTON_BG = PALETTE.brand_bg
QUIT_BUTTON_TEXT = PALETTE.brand_text
PANEL_BG = PALETTE.panel_bg
BUTTON_BG = PALETTE.button_bg
BUTTON_HOVER = PALETTE.button_hover
BUTTON_PRESSED = PALETTE.button_pressed
TEXT_COLOR = PALETTE.text
TEXT_STRONG = PALETTE.text_strong
TEXT_MUTED = PALETTE.text_muted
ACCENT_TEXT = PALETTE.accent_text
COLORED_TEXT = PALETTE.colored_text
BORDER = PALETTE.border
ACCENT = PALETTE.accent
ACCENT_HOVER = PALETTE.accent_hover
# Translucent ACCENT for selected rows, so coloured text in them still reads.
ACCENT_SELECTION = "rgba({}, {}, {}, 0.45)".format(
    *(int(ACCENT[i:i + 2], 16) for i in (1, 3, 5))
)
ICON_COLOR = PALETTE.icon
ALTERNATE_ROW_BG = PALETTE.alternate_row
FAINT_TEXT = PALETTE.faint_text
HOME_MARKER_COLOR = PALETTE.home_marker
PROBE_PART_FILL = PALETTE.probe_part_fill
PROBE_PART_EDGE = PALETTE.probe_part_edge
GRID_MINOR_COLOR = PALETTE.grid_minor
GRID_MAJOR_COLOR = PALETTE.grid_major
GRID_TEXT_COLOR = PALETTE.grid_text
# The 3D view's simulated tool body.
TOOL_BODY_COLOR = "#408cd9"
# A tool drawn from the tool library (3D views, icons, previews): the part
# that cuts, the shank, and the holder (the old tool body blue). The same
# in every theme, like the toolpath colours.
TOOL_FLUTE_COLOR = "#f5a623"
TOOL_SHANK_COLOR = "#a3abb5"
TOOL_HOLDER_COLOR = TOOL_BODY_COLOR

# Low/medium/high status color scale, e.g. for CPU/RAM usage readouts.
STATUS_LOW = PALETTE.status_low
STATUS_MID = "#f2c94c"
STATUS_HIGH = "#eb5757"

# Idle/Active/Disabled status-dot scale - used by MainActionButton (see
# main_action_button.py) to show live state on a button without swapping
# its whole background/border the way E-Stop's tripped state does.
STATUS_DOT_IDLE = PALETTE.status_dot_idle          # present but not running
STATUS_DOT_ACTIVE = "#3d9f6e"    # green - matches the WORKSPACE_COLORS "active" green family
STATUS_DOT_DISABLED = PALETTE.status_dot_disabled  # barely there - control unavailable

# Playback transport controls (viewport Play/Pause/Stop).
PLAY_GREEN = "#2f8f4e"
PLAY_GREEN_HOVER = "#37a35a"
PAUSE_YELLOW = "#a68a1f"
PAUSE_YELLOW_HOVER = "#bd9d24"
STOP_RED = "#901142"
STOP_RED_HOVER = "#a8174f"
DISABLED_BG = PALETTE.disabled_bg
DISABLED_TEXT = PALETTE.disabled_text
DISABLED_BORDER = PALETTE.disabled_border
FOLDER_YELLOW = "#e0b23a"
# The calculator's operator keys, pressed (their face is UI_ORANGE).
ORANGE_PRESSED = "#e08a1e"

# Axis colors (position readout, axis gizmo, jog Zero buttons).
AXIS_X_COLOR = "#e05a6e"
AXIS_Y_COLOR = "#5ec26a"
AXIS_Z_COLOR = "#5b9de0"

# Wireframe box marking the machine's real travel envelope (from the
# ini's [AXIS_X]/[AXIS_Y]/[AXIS_Z] MIN_LIMIT/MAX_LIMIT) - viewport3d.py's
# "Show Machine Bounds" toggle.
MACHINE_BOUNDS_COLOR = "#0699c7"
# Short tick marks at each of the box's 8 corners, emphasizing them
# against the grid lines/box edges - a contrasting warm color against
# MACHINE_BOUNDS_COLOR's cool blue.
MACHINE_BOUNDS_CORNER_COLOR = "#ffab40"

# Toolpath preview colors (3D viewport backplot + gcode editor syntax),
# matching the viewport legend: G0 rapid / G1 linear / G2-G3 arc / tool
# overload / stock. "Overload" and "stock" are legend-only concepts for
# now (no live spindle-load data or stock model exists yet to render).
# The UI's orange (Start from line, Home needed, badges, the calculator's
# operator keys). The rapid moves' default too, but the operator can
# recolour the rapids (below) without touching the UI.
UI_ORANGE = "#ffab40"
# The top bar's unit button (tap: G21 / G20): mm in the accent blue of a
# selected toggle (white text), inch in the rapid orange (dark text), so
# the less usual unit stands out.
UNIT_MM_COLOR = ACCENT
UNIT_MM_TEXT = ACCENT_TEXT
UNIT_INCH_COLOR = UI_ORANGE
UNIT_INCH_TEXT = "#1b2333"

# The path colours' defaults in this theme. The operator can change each
# one in Settings > 3D View > Colors (toolpath_colors.py, saved per theme).
# A group's colour (hal_graph.GROUP_COLORS of them), picked in its menu.
HAL_GROUP_COLORS = (
    ("Blue", "#4f8ff7"),
    ("Green", "#3ccf8e"),
    ("Yellow", "#f2c94c"),
    ("Orange", "#ff9f43"),
    ("Purple", "#b392f0"),
    ("Pink", "#e8679b"),
    ("Grey", "#8a94a8"),
)
_SLOT_TEAL = "#2ec4c4"
# How far the slot colours are mixed toward a neutral grey: the group
# colours at full strength glared as path lines; 40 % keeps each hue
# and is about as soft as the old slot colours.
_SLOT_SOFTEN = 0.4
_SLOT_SOFTEN_GREY = "#7a8496"


def _soften(color, amount=_SLOT_SOFTEN, toward=_SLOT_SOFTEN_GREY):
    """`color` mixed `amount` (0-1) of the way to `toward`, as #rrggbb."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(toward[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * (1 - amount) + y * amount):02x}" for x, y in zip(a, b))


# A User Data value's colour (Design, CAD Kernel plugin), by its number in
# the saved part: the group colours, darker in White, where they are also
# the text of a value on a light card.
USER_DATA_COLORS = tuple(
    (name, _soften(color, 0.35, "#000000") if ACTIVE_UI_THEME == "White" else color)
    for name, color in HAL_GROUP_COLORS)

_SLOT_COLOR_ORDER = tuple(_soften(color) for color in (
    *(color for name, color in HAL_GROUP_COLORS if name != "Grey"),
    _SLOT_TEAL, dict(HAL_GROUP_COLORS)["Grey"]))

TOOLPATH_COLOR_DEFAULTS = {
    "feed": PALETTE.toolpath_feed,         # G1 / G2 / G3 cutting moves, not yet run
    "rapid": UI_ORANGE,                    # G0 moves, not yet run
    "plunge": "#9d5bd1",                   # a feed move that's pure Z (no X/Y change)
    "finished": PALETTE.toolpath_finished, # segments the tool has already followed
    # The program line selected on the Program page (Start from line),
    # drawn thick over the path.
    "selected_line": PALETTE.toolpath_selected_line,
    "out_of_bounds": "#eb5757",            # outside the machine's travel, or in a zone
    # The tool's live trace while the M6 routine (tool change, rack
    # included) or the tool length sensor routine moves it, so those moves
    # read apart from jogs and the program's own path.
    "tool_change": "#f06fd1",
    "tls": "#c6e04a",
    "jog": UI_ORANGE,                      # jogs and MDI moves
    # Rack slots 1-8 (slot 9 takes slot 1's again...): the SLOT box of a
    # tool the loaded program uses, and that tool's cutting moves. The HAL
    # section's group header colours, in order and softened (_soften), so
    # one set of colours names things across the app; teal is the 8th
    # (groups have 7) and grey goes last, the least seen.
    **{f"slot_{n}": color for n, color in enumerate(_SLOT_COLOR_ORDER, start=1)},
}
SLOT_COLOR_COUNT = 8


def _toolpath_colors():
    from . import toolpath_colors
    try:
        saved = toolpath_colors.load(PALETTE.name)
    except ValueError:
        saved = {}
    return {**TOOLPATH_COLOR_DEFAULTS, **saved}


TOOLPATH_COLORS = _toolpath_colors()
TOOLPATH_RAPID_COLOR = TOOLPATH_COLORS["rapid"]
TOOLPATH_FEED_COLOR = TOOLPATH_COLORS["feed"]
TOOLPATH_PLUNGE_COLOR = TOOLPATH_COLORS["plunge"]
TOOLPATH_ARC_COLOR = "#5b9de0"       # G2/G3 arc cutting moves - not yet run
TOOLPATH_OVERLOAD_COLOR = "#e0973a"  # tool buried in material / spindle overload
TOOLPATH_STOCK_COLOR = "#6b7280"     # remaining uncut stock outline
TOOLPATH_FINISHED_COLOR = TOOLPATH_COLORS["finished"]
TOOLPATH_OUT_OF_BOUNDS_COLOR = TOOLPATH_COLORS["out_of_bounds"]
TOOLPATH_SELECTED_LINE_COLOR = TOOLPATH_COLORS["selected_line"]
TOOLPATH_TOOL_CHANGE_COLOR = TOOLPATH_COLORS["tool_change"]
TOOLPATH_TLS_COLOR = TOOLPATH_COLORS["tls"]
TOOLPATH_JOG_COLOR = TOOLPATH_COLORS["jog"]

# One colour per rack slot (Settings > 3D View > Colors, Slots): a tool the
# loaded program uses has its slot's colour on its SLOT box and on its
# cutting moves (viewport3d._update_program_tools).
SLOT_COLORS = tuple(TOOLPATH_COLORS[f"slot_{n}"] for n in range(1, SLOT_COLOR_COUNT + 1))
# Text on a slot number filled with one of them (they're all light).
TOOL_PATH_TEXT = "#1b2333"

# Zones (zones.py): one colour per zone type, the same in every theme, on
# the Zones map, its list and the 3D view. Keepouts and vises red, like the
# out-of-travel moves; the ATC blue as its rack; the TLS lime as its trace.
ZONE_COLORS = {
    "keepout": "#e04f5f",
    "vise": "#e0663a",
    "clamp": "#e0b23a",
    "rotary": "#9d7bf2",
    "atc": "#3aa0e0",
    "tls": "#c6e04a",
}
# A zone's fill on the map and its floor in the 3D view (pre-blended there).
ZONE_FILL_OPACITY = 0.18
# A zone's name and top Z, lying on the zone in the 3D view.
ZONE_LABEL_COLOR = "#a9b1bf"
# The fixture models (built-in vise, sensor, clamp...) in the 3D view.
ZONE_MODEL_COLOR = "#9aa4b5"
# The built-in vise's base and body: painted blue, as most vises are.
ZONE_VISE_BODY_COLOR = "#2f6db5"
# The spindle's position on the Zones map.
ZONE_SPINDLE_COLOR = STATUS_DOT_ACTIVE

# The machine setup wizard's 3D machine (machine_setup/shapes.py roles),
# the same in every theme: a grey frame, lighter moving parts, blue
# motors like the zones' ATC, yellow switches, the travel box in accent.
MACHINE_PART_COLORS = {
    "frame": "#5d6778",
    "moving": "#9aa4b5",
    "table": "#424c5c",
    "tool": "#d7deef",
    "motor": "#2f6db5",
    "switch": "#f2c94c",
    "stock": "#f08a3c",
    "travel": "#3aa0e0",
    "highlight": "#ff9f43",
}

# ncCam (STEP to G-code): the feature and operation colours in its 3D view,
# legend and playback bar, the same in every theme like the toolpath colours.
NCCAM_POCKET_COLOR = "#2bb39a"
NCCAM_HOLE_COLOR = "#4f8ff7"
NCCAM_OUTLINE_COLOR = "#9b7bf2"
NCCAM_FLATTEN_COLOR = "#8a93a6"
NCCAM_SLOPE_COLOR = "#e0b23a"
NCCAM_PART_COLOR = "#c8d4e8"
# A CAD model's edges (the CAD kernel plugin's 3D view), over NCCAM_PART_COLOR
# faces, so the part's shape reads as in a CAD program.
CAD_EDGE_COLOR = "#26324a"
# The CAD view's origin planes (XY, XZ, YZ: pick one to sketch on), and
# what is under the mouse when picking (a plane, a face, an edge): blue, as
# CAD programs show it, apart from the orange planes and from ACCENT, which
# marks what is already picked.
CAD_PLANE_COLOR = "#e8a37c"
CAD_PLANE_HOVER_COLOR = "#6f7ff5"
# A sketch's closed profiles (what Extrude will use), filled see-through
# blue under the sketch lines; the same in every theme.
CAD_SKETCH_FILL_COLOR = "#4f8ff7"
CAD_SKETCH_FILL_OPACITY = 0.35
# What an Extrude Cut will remove, previewed as a see-through red block
# (as CAD programs show a cut), apart from the light part and the blue
# profiles; the same in every theme.
CAD_CUT_PREVIEW_COLOR = "#ff4d4d"
CAD_CUT_PREVIEW_OPACITY = 0.5
# What is selected in a sketch (a line, a point, a dimension): bright sky
# blue, drawn thicker, apart from ACCENT (the sketch's lines), orange (the
# rubber band, the dimension being typed) and the muted construction lines;
# the same in every theme.
CAD_SKETCH_SELECTED_COLOR = "#1fb6ff"
# A sketch's constraint badges (horizontal, parallel, tangent, ...): green,
# as CAD programs show them, apart from the blue lines and the white
# dimensions; the same in every theme.
CAD_SKETCH_CONSTRAINT_COLOR = "#3ccf8e"
# A sketch's dimensions (lines, arrowheads): violet, readable both on the
# dark background and over the light grey part (white vanished on it);
# their values sit on a PANEL_BG chip at CAD_DIMENSION_CHIP_OPACITY.
CAD_SKETCH_DIMENSION_COLOR = "#b07cff"
# A node sketch's construction guides (the Construction node's), dotted,
# with a dot at each point a copy can go: lime, the colour of the points
# wire that carries them, apart from the blue shapes; every theme.
CAD_CONSTRUCTION_COLOR = "#9ad94f"
# An extrude on two sides (Two Sides, Symmetric): side 1 (Distance) and
# side 2 (Distance 2) previewed as see-through blocks in these colours,
# matched by a dot before each distance in the panel; the same in every
# theme.
CAD_SIDE_ONE_COLOR = "#2fb4ff"
CAD_SIDE_TWO_COLOR = "#ffb347"
CAD_SIDE_OPACITY = 0.35
# The extrude being set, its own material drawn solid (lit as the part)
# in each side's colour: a muted steel blue and a tan, calmer than the
# bright side colours of its arrows and dots, so the white part and the
# edges still read; lit, their faces come out about #5f93b5 / #a79275.
CAD_SIDE_ONE_SOLID_COLOR = "#70add5"
CAD_SIDE_TWO_SOLID_COLOR = "#c4ac8a"
CAD_DIMENSION_CHIP_OPACITY = 0.85
# The sketch dimensions' colours to pick from (Settings > Design >
# Viewport, design_view_config.DIMENSION_COLORS): lines, arrows and value
# alike. Apart from the blue shapes, the green constraints, the orange
# dimension being typed and the sky blue selection; the same in every
# theme ("dark" for a White theme's light view).
CAD_DIMENSION_COLORS = {
    "violet": CAD_SKETCH_DIMENSION_COLOR,
    "sky": "#7fd3ff",
    "magenta": "#e86bd6",
    "yellow": "#ffd84d",
    "white": "#f2f4f7",
    "dark": "#2b3038",
}
# A sketch's lines and points (Settings > Design > Viewport, keys of
# design_view_config.SKETCH_COLORS). "auto": well apart from the view's
# background and its grid, without the glare of full white. They were the accent, which in Blue is
# about the grid's own brightness.
CAD_SKETCH_COLORS = {
    "auto": "#3a465c" if ACTIVE_UI_THEME == "White" else "#c6d0e0",
    "white": "#f2f4f7",
    "soft": "#c6d0e0",
    "gray": "#929db1",
    "yellow": "#ffd84d",
    "sky": "#7fd3ff",
    "dark": "#1b2333",
    "theme": ACCENT,
}


def cad_sketch_halo(color):
    """The thin edge round a sketch line of `color`, dark round a light one:
    a sketch is drawn both on the background and on the light part, and a
    white line would vanish on the part."""
    red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    light = (0.299 * red + 0.587 * green + 0.114 * blue) / 255 > 0.3
    return "#0d1526" if light else "#ffffff"


# The panels floating over a 3D view in a fixed look instead of the
# theme's, for operators who find them hard to see over the scene: the
# Design view's (sketch panel, value box, view bars; Settings > Design)
# and the machine view's (view and navigation bars, tool slots; Settings
# > 3D View, widgets/panel_look.py). The keys are
# design_view_config.PANEL_LOOKS; each role's colour. The accent and the
# coloured buttons stay the theme's. "dark" is for the White theme's
# light view, as "white" is for the dark themes.
CAD_PANEL_LOOKS = {
    "gray": {"panel_bg": "#4a4f57", "button_bg": "#5b616b", "button_hover": "#6a717c", "border": "#7a828d",
             "text": "#e6e8eb", "text_strong": "#ffffff", "text_muted": "#bcc1c8",
             "disabled_bg": "#50555d", "disabled_text": "#9aa0a8", "disabled_border": "#646a73"},
    "white": {"panel_bg": "#f6f7f9", "button_bg": "#e4e7ec", "button_hover": "#d4d9e0", "border": "#b6bdc7",
              "text": "#2b3038", "text_strong": "#11151a", "text_muted": "#68707c",
              "disabled_bg": "#eceef1", "disabled_text": "#8a919b", "disabled_border": "#cdd2d9"},
    # The Dark Blue theme's own panel colours.
    "dark": {"panel_bg": "#101827", "button_bg": "#1b2333", "button_hover": "#26314a", "border": "#2c374d",
             "text": "#cfd6e4", "text_strong": "#ffffff", "text_muted": "#7f8aa3",
             "disabled_bg": "#161d2c", "disabled_text": "#5b6478", "disabled_border": "#232c3f"},
}
# The HAL node page (hal_nodes_page.py, hal_node_canvas.py): a colour per
# HAL type for pins, wires and the Add Input / Output menus, the same in
# every theme so a type reads the same everywhere; mid tones that show on
# the dark canvases and the White one.
HAL_TYPE_COLORS = {
    "bit": "#3ccf8e",
    "float": "#4f8ff7",
    "s32": "#f2c94c",
    "u32": "#ff9f43",
    "s64": "#e0b23c",
    "u64": "#e8873a",
    "port": "#b392f0",
}
HAL_UNKNOWN_TYPE_COLOR = "#8a94a8"   # a pin whose type isn't known yet
# The CAD Kernel plugin's Nodes view (design_nodes): a colour per port
# type, as HAL's types have (a plane in the 3D view's plane colour).
DESIGN_PORT_COLORS = {
    "number": "#3ccf8e",
    "plane": "#e8a37c",
    "sketch": "#4fb3d9",
    "body": "#c8d4e8",
    "option": "#b392f0",
    "text": "#f2c94c",          # a numbers list ("1, 3-4")
    "corners": "#ff9f43",       # a Corner Selection's wire
    "edges": "#e07bd0",         # an Edge Selection's wire
    "points": CAD_CONSTRUCTION_COLOR,   # a Construction node's points (clones go there)
}
HAL_NOTE_COLOR = "#f2c94c"           # sticky notes, drawn faint
HAL_NOTE_OPACITY = 0.16
HAL_GROUP_OPACITY = 0.08             # group frames, their colour this faint
# The HAL view's grid lines, faint so the wires and cards stand out.
HAL_GRID_MINOR_OPACITY = 0.18
HAL_GRID_MAJOR_OPACITY = 0.22
HAL_GROUP_TITLE_OPACITY = 0.32       # and their title strip
# The HAL view's selection (nodes, pins, wires, groups, the selection
# box): the 3D view's machine-bounds blue, which stands out on every
# theme's cards where the accent didn't.
HAL_SELECTED_COLOR = MACHINE_BOUNDS_COLOR
HAL_SELECTED_GLOW_OPACITY = 0.35     # the halo round a selected card
HAL_SELECTED_PIN_OPACITY = 0.22      # the band behind a selected pin's row
# The HAL text preview: lines not saved yet, a faint band in this colour.
HAL_CHANGED_LINE_COLOR = "#f2c94c"
HAL_CHANGED_LINE_OPACITY = 0.26
# A split node's cards (inputs / outputs): their title bar tinted violet.
HAL_SPLIT_HEADER_COLOR = "#9b6dff"
HAL_SPLIT_HEADER_OPACITY = 0.38
# A node's instances (more cards of the same node): their title bar orange,
# apart from the split cards' violet and the selection's blue.
HAL_INSTANCE_HEADER_COLOR = "#ff9f43"
HAL_INSTANCE_HEADER_OPACITY = 0.36
# A container's card (several nodes drawn as one) and its port panels:
# indigo, apart from the instances' orange and the split cards' violet.
HAL_CONTAINER_COLOR = "#7986cb"
HAL_CONTAINER_HEADER_OPACITY = 0.42
# The HAL tree's branch folders.
HAL_TREE_FOLDER_COLOR = "#e2b553"
# A HAL wire whose value is changing (a jog): dashes run along it from the
# writer to the readers, in the strong text colour so they show over every
# type colour on each theme; the Monitor node's frame is cyan, apart from
# the selection's blue and the containers' indigo.
HAL_FLOW_COLOR = TEXT_STRONG
HAL_MONITOR_COLOR = "#26c6da"
# Lamp nodes (a Monitor shown as a light, see hal_graph.LAMP_COLORS): the
# lit colour of each choice; unlit is the same colour much darker.
HAL_LAMP_COLORS = {
    "red": "#ff4d4f",
    "yellow": "#ffc53d",
    "green": "#3ddc84",
    "blue": "#40a9ff",
    "white": "#f2f4f8",
}
# A pin's live value beside its name: on the graph's own background (the
# theme's), so a still value sits quietly in the card; while it changes,
# dark blue text on white, so the moving ones stand out.
HAL_VALUE_BG = APP_BG
HAL_VALUE_TEXT = TEXT_STRONG
HAL_VALUE_CHANGED_BG = "#ffffff"
HAL_VALUE_CHANGED_TEXT = "#1b3a6b"
# The HAL tree's Watch lamps for a bit, as Halshow's: yellow on, dark red off.
HAL_BIT_ON_COLOR = "#f2c94c"
HAL_BIT_OFF_COLOR = "#8a2b2b"
# HAL_GROUP_COLORS: defined with the toolpath colours (the slots share them).
# The simulated stock in the preview: orange for every material, so it reads
# apart from the light part it is cut down to.
NCCAM_STOCK_COLOR = "#f08a3c"
# A stock held in a vise zone (Zones page): the same orange as ncCam's
# (see-through in the 3D view by Settings > 3D View > Global).
ZONE_STOCK_COLOR = NCCAM_STOCK_COLOR
# The parallels the stock sits on in a vise: gold, apart from the light
# jaws, the blue body and the orange stock.
ZONE_PARALLEL_COLOR = "#e3c84a"
NCCAM_BG_CENTER = PALETTE.nccam_bg_center
NCCAM_ZERO_COLOR = "#f2f4f8"
NCCAM_THROUGH_COLOR = "#e8622c"
NCCAM_ISLAND_COLOR = "#c9d1de"
NCCAM_FEATURE_COLORS = {
    "pocket": NCCAM_POCKET_COLOR,
    "hole": NCCAM_HOLE_COLOR,
    "outline": NCCAM_OUTLINE_COLOR,
    "flatten": NCCAM_FLATTEN_COLOR,
    "slope": NCCAM_SLOPE_COLOR,
    # The part designer's feature kinds.
    "through": NCCAM_THROUGH_COLOR,
    "island": NCCAM_ISLAND_COLOR,
}
# Swatches on the material cards.
NCCAM_MATERIAL_COLORS = {
    "softwood": "#e3b98c",
    "hardwood": "#a8683f",
    "mdf": "#c9a27a",
    "plastic": "#e6e9ef",
    "aluminium": "#b9c2cc",
    "foam": "#d9c7ae",
}

# "Start from line" armed - on its toggle and on Play while active. Same
# orange as rapid moves; it's light, so the label on it is dark.
START_LINE_ORANGE = UI_ORANGE
START_LINE_ORANGE_HOVER = "#ffbd66"
START_LINE_TEXT = "#1b2333"

# Home buttons: G28 blinks orange while the machine is on but not homed
# (after Reset), and a Home button is green while its axes home.
HOME_NEEDED_COLOR = UI_ORANGE
HOMING_COLOR = "#3d9f6e"
HOME_STATE_TEXT = START_LINE_TEXT    # text on either fill

# One color per work coordinate system (G54..G59.3), cycled by index, so a
# loaded program that uses multiple workspaces reads as visually distinct
# groups in the 3D preview - same palette family as the radial menu's
# per-page tints (see RADIAL_PAGE_COLORS) but kept separate
# since the two never need to match each other.
WORKSPACE_COLORS = [
    "#3dab9f",  # G54 - teal
    "#3d9f6e",  # G55 - green
    "#b08a3d",  # G56 - amber
    "#a3486f",  # G57 - rose
    "#7a5fc4",  # G58 - violet
    "#22d3ee",  # G59 - bright cyan (lighter than the blue 3D tool, which hid its marker)
    "#c46b3d",  # G59.1 - orange
    "#9f3d6e",  # G59.2 - magenta
    "#6e9f3d",  # G59.3 - olive
]

# The radial menu's per-page segment tints.
RADIAL_PAGE_COLORS = [
    ACCENT,     # blue
    "#3d9f6e",  # green
    "#b08a3d",  # amber
    "#a3486f",  # rose
    "#7a5fc4",  # violet
]

# Default G-code editor palette (gcode_editor.DEFAULT_SYNTAX_THEME).
SYNTAX_COLORS = dict(PALETTE.syntax)

TAB_STYLE = (
    "QTabWidget::pane {"
    f"border-top: 2px solid {BORDER};"
    "}"
    "QTabBar::tab {"
    f"background-color: transparent; color: {TEXT_COLOR}; "
    "padding: 6px 14px; border: 1px solid transparent; border-bottom: none;"
    "}"
    "QTabBar::tab:selected {"
    f"background-color: {BUTTON_HOVER}; color: {TEXT_STRONG}; font-weight: 700; "
    f"border: 1px solid {BORDER}; border-bottom: none; "
    "border-top-left-radius: 4px; border-top-right-radius: 4px;"
    "}"
    f"QTabBar::tab:hover:!selected {{ color: {TEXT_STRONG}; }}"
)

BUTTON_STYLE = (
    "QPushButton {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px;"
    "}"
    f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
)

TOGGLE_STYLE = (
    "QPushButton {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px;"
    "}"
    "QPushButton:checked {"
    f"background-color: {ACCENT}; color: {COLORED_TEXT}; border: 1px solid {ACCENT_HOVER};"
    "}"
    f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
)

# Every QCheckBox. Qt's own indicator follows the desktop palette and was
# all but invisible on the dark panels, so the box is drawn here: a
# TEXT_MUTED outline that reads on PANEL_BG in every theme, ACCENT when
# ticked, and big enough for a finger (the whole label is tappable too).
CHECKBOX_STYLE = (
    "QCheckBox {"
    f"color: {TEXT_COLOR}; spacing: 10px; padding: 4px 0px; background: transparent;"
    "}"
    "QCheckBox::indicator {"
    f"width: 20px; height: 20px; border: 2px solid {TEXT_MUTED}; border-radius: 4px; "
    f"background-color: {BUTTON_BG};"
    "}"
    "QCheckBox::indicator:checked {"
    f"background-color: {ACCENT}; border: 2px solid {ACCENT_HOVER}; image: none;"
    "}"
    "QCheckBox::indicator:disabled {"
    f"background-color: {DISABLED_BG}; border: 2px solid {DISABLED_BORDER};"
    "}"
    f"QCheckBox:disabled {{ color: {DISABLED_TEXT}; }}"
)

PANEL_STYLE = f"background-color: {PANEL_BG}; border-radius: 4px;"

# A light, full-width title strip for a panel section (e.g. fixedside.py's
# Spindle/Offset/Main headers) - deliberately the opposite of PANEL_BG
# (light on dark, dark on light) so it reads as a distinct header bar rather than blending into the section
# body below it.
SECTION_HEADER_BG = PALETTE.section_header_bg
SECTION_HEADER_TEXT = PALETTE.section_header_text
SECTION_HEADER_STYLE = (
    f"background-color: {SECTION_HEADER_BG}; color: {SECTION_HEADER_TEXT}; "
    "font-weight: 600; padding: 1px 8px; border-top-left-radius: 4px; "
    "border-top-right-radius: 4px;"
)

PLAY_BUTTON_STYLE = (
    "QPushButton {"
    f"background-color: {PLAY_GREEN}; color: {COLORED_TEXT}; "
    f"border: 1px solid {PLAY_GREEN_HOVER}; border-radius: 4px; padding: 4px;"
    "}"
    f"QPushButton:hover {{ background-color: {PLAY_GREEN_HOVER}; }}"
    "QPushButton:disabled {"
    f"background-color: {DISABLED_BG}; color: {DISABLED_TEXT}; "
    f"border: 1px solid {DISABLED_BORDER};"
    "}"
)

START_LINE_PLAY_STYLE = (
    "QPushButton {"
    f"background-color: {START_LINE_ORANGE}; color: {START_LINE_TEXT}; "
    f"border: 1px solid {START_LINE_ORANGE_HOVER}; border-radius: 4px; padding: 4px;"
    "}"
    f"QPushButton:hover {{ background-color: {START_LINE_ORANGE_HOVER}; }}"
    "QPushButton:disabled {"
    f"background-color: {DISABLED_BG}; color: {DISABLED_TEXT}; "
    f"border: 1px solid {DISABLED_BORDER};"
    "}"
)

START_LINE_TOGGLE_STYLE = (
    "QPushButton {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px;"
    "}"
    f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
    "QPushButton:checked {"
    f"background-color: {START_LINE_ORANGE}; color: {START_LINE_TEXT}; "
    f"border: 1px solid {START_LINE_ORANGE_HOVER};"
    "}"
    f"QPushButton:checked:hover {{ background-color: {START_LINE_ORANGE_HOVER}; }}"
    f"QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
)

PAUSE_BUTTON_STYLE = (
    "QPushButton {"
    f"background-color: {PAUSE_YELLOW}; color: {COLORED_TEXT}; "
    f"border: 1px solid {PAUSE_YELLOW_HOVER}; border-radius: 4px; padding: 4px;"
    "}"
    f"QPushButton:hover {{ background-color: {PAUSE_YELLOW_HOVER}; }}"
    "QPushButton:disabled {"
    f"background-color: {DISABLED_BG}; color: {DISABLED_TEXT}; "
    f"border: 1px solid {DISABLED_BORDER};"
    "}"
)

STOP_BUTTON_STYLE = (
    "QPushButton {"
    f"background-color: {STOP_RED}; color: {COLORED_TEXT}; "
    f"border: 1px solid {STOP_RED_HOVER}; border-radius: 4px; padding: 4px;"
    "}"
    f"QPushButton:hover {{ background-color: {STOP_RED_HOVER}; }}"
    "QPushButton:disabled {"
    f"background-color: {DISABLED_BG}; color: {DISABLED_TEXT}; "
    f"border: 1px solid {DISABLED_BORDER};"
    "}"
)

CLOSE_BUTTON_STYLE = (
    "QPushButton {"
    f"background-color: {PALETTE.close_bg}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 18px; padding: 2px;"
    "}"
    f"QPushButton:hover {{ background-color: {PALETTE.close_hover}; }}"
)

# Sidebar's Shutdown nav button - same 4px-radius rectangular shape every
# other sidebar button uses (unlike CLOSE_BUTTON_STYLE's circular/pill
# shape, meant for a small dialog-close button), just in the danger-red
# palette instead of the neutral one.
SHUTDOWN_BUTTON_STYLE = (
    "QPushButton {"
    f"background-color: {TEXT_COLOR}; color: {APP_BG}; font-weight: 500; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 2px;"
    "}"
    f"QPushButton:hover {{ background-color: {STOP_RED_HOVER}; }}"
)

TOOLTIP_STYLE = (
    "QToolTip {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; padding: 4px 6px;"
    "}"
)

# Appended to a button style for text buttons in page headers/toolbars
# (Program tabs, Tool Table): more room left and right of the label.
WIDE_BUTTON_PADDING = " QPushButton { padding: 4px 14px; }"

# App-wide scrollbars: slim, no arrow buttons, a rounded handle that
# lightens on hover and turns ACCENT while dragged.
SCROLLBAR_HANDLE = PALETTE.scrollbar_handle
SCROLLBAR_HANDLE_HOVER = PALETTE.scrollbar_handle_hover
DEFAULT_SCROLLBAR_WIDTH = 10


def scrollbar_style(width=DEFAULT_SCROLLBAR_WIDTH):
    """SCROLLBAR_STYLE at `width` px (Settings > Interface)."""
    width = int(width)
    return (
        "QScrollBar:vertical {"
        f"background: {PANEL_BG}; width: {width}px; margin: 0px; border: none;"
        "}"
        "QScrollBar:horizontal {"
        f"background: {PANEL_BG}; height: {width}px; margin: 0px; border: none;"
        "}"
        "QScrollBar::handle:vertical {"
        f"background: {SCROLLBAR_HANDLE}; min-height: 32px; border-radius: 4px; margin: 2px;"
        "}"
        "QScrollBar::handle:horizontal {"
        f"background: {SCROLLBAR_HANDLE}; min-width: 32px; border-radius: 4px; margin: 2px;"
        "}"
        f"QScrollBar::handle:hover {{ background: {SCROLLBAR_HANDLE_HOVER}; }}"
        f"QScrollBar::handle:pressed {{ background: {ACCENT}; }}"
        "QScrollBar::add-line, QScrollBar::sub-line {"
        "width: 0px; height: 0px; border: none; background: none;"
        "}"
        "QScrollBar::add-page, QScrollBar::sub-page { background: none; }"
        f"QAbstractScrollArea::corner {{ background: {PANEL_BG}; }}"
    )


SCROLLBAR_STYLE = scrollbar_style()

COMBO_STYLE = (
    "QComboBox {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 6px;"
    "}"
    f"QComboBox:hover {{ background-color: {BUTTON_HOVER}; }}"
    "QComboBox QAbstractItemView {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; "
    f"selection-background-color: {ACCENT}; border: 1px solid {BORDER};"
    "}"
)

MENU_STYLE = (
    "QMenu {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px;"
    "}"
    "QMenu::item {"
    f"color: {TEXT_COLOR}; padding: 4px 24px 4px 12px; border-radius: 4px;"
    "}"
    f"QMenu::item:selected {{ background-color: {ACCENT}; color: {ACCENT_TEXT}; }}"
    f"QMenu::separator {{ background-color: {BORDER}; height: 1px; margin: 4px 0px; }}"
)

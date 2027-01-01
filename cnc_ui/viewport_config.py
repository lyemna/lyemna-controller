# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""QSettings-backed default visibility for the 3D viewport's View menu
toggles - these are the startup state Viewport3DWidget applies to its
View menu actions, which the user can still toggle per-session from the
menu itself afterward.

path_dimensions, coordinates, and machine_bounds mirror
checkboxes that exist in the View menu but have no backing feature yet
(see viewport3d.py's _build_top_right_panel) - their defaults are stored
and applied to the (currently inert) checkbox state for consistency, but
don't yet control anything in the 3D scene.
"""

from PySide6.QtCore import QSettings

from .design_view_config import PANEL_LOOKS
from .radial_menu_config import ORG, APP

DEFAULT_VISIBILITY = {
    "grid": True,
    "fine_grid": False,
    "grid_numbers": True,
    "gizmo": True,
    "tool": True,
    "toolpath": True,
    "path_dimensions": True,
    "coordinates": True,
    "machine_bounds": False,
    "tool_slots": True,
    "view_panel": True,
    "navigation_panel": True,
    "legend": True,
    "zones": True,
}

# Global (non-visibility) viewport defaults - currently just the origin
# gizmo's style: "axes" (3D XYZ marker) or "crosshair" (flat red X-line /
# green Y-line spanning the grid). Stored separately from DEFAULT_VISIBILITY
# since it's not a show/hide toggle.
DEFAULT_GLOBALS = {
    "gizmo_crosshair": False,
    "grid_number_scale": 1.0,
    "part_mesh_quality": "normal",
    # ncCam's simulated stock (Preview playback): how fine its grid is
    # (SIM_DETAIL). Finer shows smaller details and plays slower.
    "nccam_sim_detail": "normal",
    # Smooth lines (anti-aliasing, 4x MSAA) in the 3D views (Settings >
    # 3D View): without it the paths and the grid show stair-stepped
    # pixels. About 7 ms more per frame on the Pi 5 (60 -> 67 ms with a
    # dense path); off for the fastest orbit.
    "smooth_lines": True,
    # How see-through the tool is in both 3D views (Settings > 3D View > Tools), in
    # percent: 0 is solid. A little see-through by default, so the path
    # under the tool still shows. Capped below 100 so the tool never
    # vanishes (View > Show Tool hides it).
    "tool_transparency": 25,
    # Draw the tool's holder in both 3D views (Settings > 3D View > Tools). Off by
    # default: only the bit shows, which leaves more of the part in sight.
    "show_tool_holder": False,
    # How see-through a stock held in a vise zone is in the 3D view
    # (Settings > 3D View > Global), in percent: 0 is solid, the default,
    # like a real block; raise it to see the parallels and jaws behind.
    "stock_transparency": 0,
    # The colour of the view and navigation bars and the tool slots over
    # the 3D views (Settings > Theme > 3D View Panels): a key of
    # PANEL_LOOKS, shared with the Design view. White by default, so the
    # camera buttons stand out over the scene (widgets/panel_look.py).
    "panel_look": "white",
}
MAX_TOOL_TRANSPARENCY = 90
MAX_STOCK_TRANSPARENCY = 90


def _clamp_percent(percent, key, highest):
    try:
        percent = int(round(float(percent)))
    except (TypeError, ValueError, OverflowError):    # junk, NaN, infinity
        return DEFAULT_GLOBALS[key]
    return min(highest, max(0, percent))


def clamp_tool_transparency(percent):
    return _clamp_percent(percent, "tool_transparency", MAX_TOOL_TRANSPARENCY)


def clamp_stock_transparency(percent):
    return _clamp_percent(percent, "stock_transparency", MAX_STOCK_TRANSPARENCY)


def stock_opacity(percent=None):
    """VTK opacity (1 solid) of a vise zone's stock for a transparency in
    percent; the saved one when `percent` is None."""
    if percent is None:
        percent = load_globals().get("stock_transparency", 0)
    return 1.0 - clamp_stock_transparency(percent) / 100.0


def tool_opacity(percent=None):
    """VTK opacity (1 solid) for a transparency in percent; the saved one
    when `percent` is None."""
    if percent is None:
        percent = load_globals().get("tool_transparency", 0)
    return 1.0 - clamp_tool_transparency(percent) / 100.0

# How finely a designed part is meshed for the 3D views: grid cells along
# its longer side. More is smoother (and slower to build and draw).
PART_MESH_QUALITY = {"draft": 200, "normal": 400, "fine": 900}


def part_mesh_cells():
    """Cells along a designed part's longer side, from the saved quality
    (the default for an unknown value)."""
    quality = load_globals().get("part_mesh_quality", DEFAULT_GLOBALS["part_mesh_quality"])
    return PART_MESH_QUALITY.get(quality, PART_MESH_QUALITY[DEFAULT_GLOBALS["part_mesh_quality"]])


def load_visibility():
    settings = QSettings(ORG, APP)
    settings.beginGroup("viewport_defaults")
    visibility = {}
    for key, default in DEFAULT_VISIBILITY.items():
        value = settings.value(key, default)
        # QSettings round-trips bools as the string "true"/"false" on some
        # platforms (notably the INI-format backend used on Windows/Linux
        # when no native registry-style store is available) rather than a
        # real bool, so normalize explicitly instead of trusting the type.
        if isinstance(value, str):
            value = value.strip().lower() == "true"
        visibility[key] = bool(value)
    settings.endGroup()
    return visibility


def save_visibility(visibility):
    settings = QSettings(ORG, APP)
    settings.beginGroup("viewport_defaults")
    for key in DEFAULT_VISIBILITY:
        settings.setValue(key, bool(visibility.get(key, DEFAULT_VISIBILITY[key])))
    settings.endGroup()


def reset_visibility():
    settings = QSettings(ORG, APP)
    settings.beginGroup("viewport_defaults")
    settings.remove("")
    settings.endGroup()
    return dict(DEFAULT_VISIBILITY)


# ncCam simulation detail: (cells along the stock's longer side, smallest
# cell in mm). Normal is the grid the checks use; each step finer costs
# about 2-3 times the cutting time, and more cells to draw.
SIM_DETAIL = {"fast": (350, 0.3), "normal": (500, 0.2), "fine": (800, 0.12), "finest": (1100, 0.08)}


def sim_detail():
    """(cells, min_cell) for ncCam's playback stock, from the saved choice
    (Normal for an unknown value)."""
    key = load_globals().get("nccam_sim_detail", DEFAULT_GLOBALS["nccam_sim_detail"])
    return SIM_DETAIL.get(key, SIM_DETAIL[DEFAULT_GLOBALS["nccam_sim_detail"]])


def clean_panel_look(look):
    """`look` when it is a PANEL_LOOKS key, else the default (settings
    files are input too)."""
    keys = [key for key, _label in PANEL_LOOKS]
    return look if isinstance(look, str) and look in keys else DEFAULT_GLOBALS["panel_look"]


def load_globals():
    settings = QSettings(ORG, APP)
    settings.beginGroup("viewport_globals")
    values = {}
    for key, default in DEFAULT_GLOBALS.items():
        value = settings.value(key, default)
        if isinstance(default, bool):
            # QSettings round-trips bools as the string "true"/"false" on
            # some platforms (notably the INI-format backend used on
            # Windows/Linux when no native registry-style store is
            # available) rather than a real bool, so normalize explicitly
            # instead of trusting the type.
            if isinstance(value, str):
                value = value.strip().lower() == "true"
            values[key] = bool(value)
        else:
            try:
                values[key] = type(default)(value)
            except (TypeError, ValueError):
                values[key] = default
    settings.endGroup()
    values["tool_transparency"] = clamp_tool_transparency(values["tool_transparency"])
    values["stock_transparency"] = clamp_stock_transparency(values["stock_transparency"])
    values["panel_look"] = clean_panel_look(values["panel_look"])
    return values


def save_globals(values):
    """Save the keys in `values`; the others keep their saved value (two
    Settings pages share this group: 3D View and Tools)."""
    values = {**load_globals(), **values}
    values["panel_look"] = clean_panel_look(values.get("panel_look"))
    settings = QSettings(ORG, APP)
    settings.beginGroup("viewport_globals")
    for key, default in DEFAULT_GLOBALS.items():
        value = values.get(key, default)
        settings.setValue(key, bool(value) if isinstance(default, bool) else type(default)(value))
    settings.endGroup()


def reset_globals(keys=None):
    """Back to the defaults: `keys` only, or all of them."""
    settings = QSettings(ORG, APP)
    settings.beginGroup("viewport_globals")
    for key in (DEFAULT_GLOBALS if keys is None else keys):
        settings.remove(key)
    settings.endGroup()
    return load_globals()

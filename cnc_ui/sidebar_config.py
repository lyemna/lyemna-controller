# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The sidebar's buttons: which sections show, in what order (Settings ›
Sidebar). No widgets here, so it can be tested on its own.

A layout is a list of {"id": section, "shown": bool}. A section id is a
built-in section's name ("Machine", "Program"...) or "plugin:<id>" for a
plugin's sidebar page (Plugin.create_sidebar_page). The layout keeps the
plugins it has seen, so a plugin switched off and on comes back in its
place; sections that are not available now (a plugin off, HAL not
allowed) are simply not drawn.

Settings is always shown: it is the only way back to this setting.
Saved in QSettings "interface/sidebar" as JSON, checked on load (a bad
or edited value falls back to the default, never to an empty sidebar).
"""

import json
import re

# The built-in sections, (id, icon file) in their default order.
BUILTIN_SECTIONS = (
    ("Machine", "nav_machine.svg"),
    ("Program", "nav_program.svg"),
    ("Tools", "nav_tools.svg"),
    ("ATC", "nav_atc.svg"),
    ("Probe", "nav_probe.svg"),
    ("Zones", "nav_zones.svg"),
    ("Design", "nav_design.svg"),
    ("ncCam", "nav_nccam.svg"),
    ("Calculator", "nav_calculator.svg"),
    ("Plugins", "nav_plugins.svg"),
    ("HAL", "nav_hal.svg"),
    ("Settings", "nav_settings.svg"),
    ("Help", "nav_help.svg"),
)
BUILTIN_IDS = tuple(name for name, _icon in BUILTIN_SECTIONS)
# Never hidden: without it the sidebar could not be set back.
LOCKED = ("Settings",)
PLUGIN_PREFIX = "plugin:"
_PLUGIN_ID = re.compile(r"^plugin:[a-z][a-z0-9_]{2,31}$")
MAX_ENTRIES = 100
_KEY = "interface/sidebar"


def plugin_section(plugin_id):
    """The section id of a plugin's sidebar page."""
    return PLUGIN_PREFIX + plugin_id


def is_plugin_section(section):
    return isinstance(section, str) and section.startswith(PLUGIN_PREFIX)


def default_layout():
    return [{"id": name, "shown": True} for name in BUILTIN_IDS]


def check_layout(value):
    """A clean layout from `value` (parsed JSON); ValueError when it isn't
    one. Unknown ids and repeats are refused, Settings is forced shown."""
    if not isinstance(value, list) or len(value) > MAX_ENTRIES:
        raise ValueError("The sidebar layout is a list of at most 100 sections.")
    out, seen = [], set()
    for entry in value:
        if not isinstance(entry, dict) or set(entry) - {"id", "shown"}:
            raise ValueError("Each sidebar entry is {\"id\", \"shown\"}.")
        section, shown = entry.get("id"), entry.get("shown", True)
        if not isinstance(section, str) or not (section in BUILTIN_IDS or _PLUGIN_ID.match(section)):
            raise ValueError(f"Unknown sidebar section {str(section)[:40]!r}.")
        if not isinstance(shown, bool):
            raise ValueError("A sidebar entry's \"shown\" is true or false.")
        if section in seen:
            raise ValueError(f"Sidebar section {section!r} is listed twice.")
        seen.add(section)
        out.append({"id": section, "shown": shown or section in LOCKED})
    return out


def merge(layout, available):
    """The layout for the sections `available` now (ids in their default
    order): every saved entry kept in its place (unavailable ones too, so
    they come back there), a new section added shown - a built-in one
    after the built-in section before it in the default order, a plugin
    page before Settings."""
    out = [dict(entry) for entry in layout]
    have = {entry["id"] for entry in out}
    for section in available:
        if section in have:
            continue
        if section in BUILTIN_IDS:
            earlier = BUILTIN_IDS[:BUILTIN_IDS.index(section)]
            at = max((i + 1 for i, e in enumerate(out) if e["id"] in earlier), default=0)
        else:
            at = next((i for i, e in enumerate(out) if e["id"] == "Settings"), len(out))
        out.insert(at, {"id": section, "shown": True})
        have.add(section)
    return out


def shown_sections(layout, available):
    """The section ids to draw, in order: shown and available now."""
    available = set(available)
    return [e["id"] for e in layout if e["id"] in available and (e["shown"] or e["id"] in LOCKED)]


def move(layout, section, step, available=None):
    """The layout with `section` moved `step` places (-1 up, +1 down)
    among the `available` ones (all when None): hidden away sections are
    stepped over, so one tap always moves it past a visible row."""
    out = [dict(e) for e in layout]
    rows = [i for i, e in enumerate(out) if available is None or e["id"] in available]
    where = next((k for k, i in enumerate(rows) if out[i]["id"] == section), None)
    if where is None or not 0 <= where + step < len(rows):
        return out
    a, b = rows[where], rows[where + step]
    out[a], out[b] = out[b], out[a]
    return out


def place(layout, section, index, available=None):
    """The layout with `section` shown at `index` among the sidebar's
    buttons (shown_sections order, `section` itself counted where it is
    now): what a drop in Settings › Sidebar asks for. An index past the
    end puts it last. Entries that are not drawn (a plugin off) keep
    their places."""
    out = [dict(e) for e in layout]
    where = next((i for i, e in enumerate(out) if e["id"] == section), None)
    if where is None:
        return out
    available = [e["id"] for e in out] if available is None else available
    shown = shown_sections(out, available)
    target = shown[index] if 0 <= index < len(shown) else None
    entry = dict(out.pop(where), shown=True)
    if target == section:
        out.insert(where, entry)
        return out
    if target is None:
        others = [s for s in shown if s != section]
        at = 1 + max((i for i, e in enumerate(out) if e["id"] in others), default=len(out) - 1)
    else:
        at = next(i for i, e in enumerate(out) if e["id"] == target)
    out.insert(at, entry)
    return out


def set_shown(layout, section, shown):
    """The layout with `section` shown or hidden (Settings stays shown)."""
    return [dict(e, shown=bool(shown) or e["id"] in LOCKED) if e["id"] == section else dict(e)
            for e in layout]


def load(settings=None):
    """The saved layout (QSettings), or the default when none or bad."""
    if settings is None:
        from PySide6.QtCore import QSettings  # noqa: PLC0415

        from .radial_menu_config import APP, ORG  # noqa: PLC0415

        settings = QSettings(ORG, APP)
    raw = settings.value(_KEY, "")
    if not isinstance(raw, str) or not raw or len(raw) > 20000:
        return default_layout()
    try:
        return check_layout(json.loads(raw))
    except ValueError:
        return default_layout()


def save(layout, settings=None):
    layout = check_layout(layout)
    if settings is None:
        from PySide6.QtCore import QSettings  # noqa: PLC0415

        from .radial_menu_config import APP, ORG  # noqa: PLC0415

        settings = QSettings(ORG, APP)
    settings.setValue(_KEY, json.dumps(layout))
    settings.sync()
    return layout

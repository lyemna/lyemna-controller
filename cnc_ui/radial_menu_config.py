# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""QSettings-backed configuration for the viewport radial ("M") menu.

The menu has multiple pages, cycled from its center hub. Each page maps
the four compass directions (top/right/bottom/left) to an action id -
see radial_menu.py:ACTIONS for the available ids and how they're executed.
"""

from PySide6.QtCore import QSettings

ORG = "Lyemna"
APP = "LyemnaController"

DEFAULT_PAGES = [
    {
        "name": "Playback",
        "top": "play",
        "right": "load",
        "bottom": "stop",
        "left": "pause",
    },
    {
        "name": "Views",
        "top": "view_top",
        "right": "view_side",
        "bottom": "view_front",
        "left": "view_perspective",
    },
    {
        "name": "Navigate",
        "top": "nav_orbit",
        "right": "nav_zoom",
        "bottom": "nav_pan",
        "left": "nav_fit",
    },
]

_DIRECTIONS = ("top", "right", "bottom", "left")


def load_pages():
    settings = QSettings(ORG, APP)
    settings.beginGroup("radial_menu")
    size = settings.beginReadArray("pages")
    if size == 0:
        settings.endArray()
        settings.endGroup()
        return [dict(page) for page in DEFAULT_PAGES]

    pages = []
    for i in range(size):
        settings.setArrayIndex(i)
        page = {"name": settings.value("name", f"Page {i + 1}")}
        for direction in _DIRECTIONS:
            page[direction] = settings.value(direction, "none")
        pages.append(page)
    settings.endArray()
    settings.endGroup()
    return pages


def save_pages(pages):
    settings = QSettings(ORG, APP)
    settings.beginGroup("radial_menu")
    settings.beginWriteArray("pages", len(pages))
    for i, page in enumerate(pages):
        settings.setArrayIndex(i)
        settings.setValue("name", page.get("name", f"Page {i + 1}"))
        for direction in _DIRECTIONS:
            settings.setValue(direction, page.get(direction, "none"))
    settings.endArray()
    settings.endGroup()


def reset_pages():
    settings = QSettings(ORG, APP)
    settings.beginGroup("radial_menu")
    settings.remove("pages")
    settings.endGroup()
    return [dict(page) for page in DEFAULT_PAGES]

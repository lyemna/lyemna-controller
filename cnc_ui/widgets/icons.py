# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Loads .svg icons from cnc_ui/icons, cached by filename.

Shared by any widget that needs an icon file as a QIcon (radial_menu.py's
pie-menu segments, machine_panel.py's Home/Zero axis buttons, ...) instead
of each maintaining its own load-and-cache helper.

The icon files are drawn for the Dark Blue theme (light lines, cut-outs in
the dark background colours). For any other interface theme those colours
are swapped for the theme's own before the SVG is rendered, so the same
files work on a light background.
"""

import re
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .. import theme

_ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"

# Colours the icon files are drawn in -> the active theme's colour. The
# files write them as attributes (stroke="#e6edf8") or in a style
# (stroke: #e5e7eb; fill: rgb(227, 227, 227)).
_SOURCE_THEME = "Dark Blue"
_DARK_BLUE = theme.PALETTES[_SOURCE_THEME]
_RECOLOR = {
    "#e6edf8": theme.ICON_COLOR,
    "#e5e7eb": theme.ICON_COLOR,
    "rgb(227, 227, 227)": theme.ICON_COLOR,
    _DARK_BLUE.text: theme.ICON_COLOR,
    _DARK_BLUE.app_bg: theme.APP_BG,          # Shutdown and Close: dark on a light button
    _DARK_BLUE.button_bg: theme.BUTTON_BG,
}
_RECOLOR_RE = re.compile(
    "|".join(re.escape(old) + (r"(?![0-9a-fA-F])" if old.startswith("#") else "") for old in _RECOLOR),
    re.IGNORECASE,
)
_RECOLOR_LOWER = {old.lower(): new for old, new in _RECOLOR.items()}
# How faint a disabled icon is drawn (Qt's own disabled pixmap only
# applies to pixmap-based icons, not to a custom engine).
_DISABLED_OPACITY = 0.35

_icon_cache = {}


class _SvgIconEngine(QIconEngine):
    """Renders recoloured SVG data at whatever size is asked for."""

    def __init__(self, data):
        super().__init__()
        self._data = data
        self._renderer = QSvgRenderer(QByteArray(data))

    def paint(self, painter, rect, mode, state):
        if mode == QIcon.Disabled:
            painter.save()
            painter.setOpacity(painter.opacity() * _DISABLED_OPACITY)
        self._renderer.render(painter, QRectF(rect))
        if mode == QIcon.Disabled:
            painter.restore()

    def pixmap(self, size, mode, state):
        pixmap = QPixmap(size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        return pixmap

    def actualSize(self, size, mode, state):
        return QSize(size)

    def clone(self):
        return _SvgIconEngine(self._data)


def _themed_svg(path):
    """The file's SVG with the theme's colours, or None when the active
    theme draws it as it is."""
    if theme.ACTIVE_UI_THEME == _SOURCE_THEME:
        return None  # the files' own colours
    text = path.read_text(encoding="utf-8")
    themed = _RECOLOR_RE.sub(lambda m: _RECOLOR_LOWER[m.group(0).lower()], text)
    return themed.encode("utf-8") if themed != text else None


def _load(path):
    if path.suffix.lower() == ".svg":
        try:
            data = _themed_svg(path)
        except (OSError, UnicodeDecodeError):
            data = None
        if data is not None:
            return QIcon(_SvgIconEngine(data))
    return QIcon(str(path))


def icon(name):
    if not name:
        return None
    if name not in _icon_cache:
        path = _ICONS_DIR / name
        _icon_cache[name] = _load(path) if path.is_file() else None
    return _icon_cache[name]


def tinted_icon(name, color, size):
    """The icon `name` in one flat `color`, `size` px square, or an empty
    QIcon when the file is missing."""
    source = icon(name)
    if source is None:
        return QIcon()
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    source.paint(painter, pixmap.rect())
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(color))
    painter.end()
    return QIcon(pixmap)

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Panel Colour of the camera's controls over the machine 3D view
(Settings > Theme > 3D View Panels): the Top / Front / Side / Perspective
bar and the Orbit / Pan / Zoom column. (Clear / View / fullscreen and the
tool slots keep the theme's colours.)

The panels are built with the theme's styles as usual. A look other than
"theme" rewrites their stylesheets, swapping the theme's neutral colours
(panel, buttons, border, texts) for the look's (theme.CAD_PANEL_LOOKS, the
same looks as the Design view's). A rule on a coloured background (a
checked toggle on the accent) keeps its colours, so the selection still
reads as the theme's. Nothing is built twice.

Each widget keeps the style its code set (a property), so the look can
change again, or go back to the theme, without losing it. That style is
taken from ui_density.own_stylesheet: in the Desktop layout the
small-text helper keeps its own copy of each style and redoes the
widget's style from it, so the look has to replace that copy, not the
raised style on the widget.
"""

import re

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from .. import ui_density
from ..theme import (
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    CAD_PANEL_LOOKS,
    DISABLED_BG,
    DISABLED_BORDER,
    DISABLED_TEXT,
    PANEL_BG,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
)
from .icons import icon as _icon

_BLOCK = re.compile(r"\{[^{}]*\}")
# A background's colour: a hex code or a colour's name, not "transparent"
# / "none" (nothing there to keep).
_BACKGROUND = re.compile(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,8}\b|[a-zA-Z]+\b)")
_NO_COLOR = ("transparent", "none", "qlineargradient", "qradialgradient")
_BASE_STYLE = "lyemnaPanelBaseStyle"
_LOOK_STYLE = "lyemnaPanelLookStyle"
# A button whose icon follows the look: the icon file's name.
ICON_PROPERTY = "lyemnaPanelIcon"


def look_colors(look):
    """Theme colour (lower case) -> the look's colour, for `look` (a key of
    design_view_config.PANEL_LOOKS); empty for "theme" or an unknown key:
    the widgets as built."""
    colors = CAD_PANEL_LOOKS.get(look)
    if not colors:
        return {}
    roles = ((PANEL_BG, "panel_bg"), (BUTTON_BG, "button_bg"), (BUTTON_HOVER, "button_hover"),
             (BORDER, "border"), (TEXT_COLOR, "text"), (TEXT_STRONG, "text_strong"),
             (TEXT_MUTED, "text_muted"), (DISABLED_BG, "disabled_bg"),
             (DISABLED_TEXT, "disabled_text"), (DISABLED_BORDER, "disabled_border"))
    out = {}
    for theme_color, role in roles:
        # The first role wins when a theme gives two of them one colour.
        out.setdefault(theme_color.lower(), colors[role])
    return out


def text_color(colors):
    """The look's text colour (for icons), or None for the theme's look."""
    return colors.get(TEXT_COLOR.lower()) if colors else None


def _swapper(colors):
    # Each colour whole: "#fff" not inside "#ffffff", "white" not inside
    # "whitesmoke"; longest first.
    keys = sorted(colors, key=len, reverse=True)
    return re.compile(r"(?<![\w#-])(?:" + "|".join(re.escape(k) for k in keys) + r")(?![\w-])",
                      re.IGNORECASE)


def _restyle_block(text, colors, swapper):
    if any(b.lower() not in colors and b.lower() not in _NO_COLOR for b in _BACKGROUND.findall(text)):
        return text
    return swapper.sub(lambda m: colors.get(m.group(0).lower(), m.group(0)), text)


def restyle(sheet, colors):
    """`sheet` with the theme's neutral colours swapped for the look's
    (`colors`: look_colors), rule by rule; unchanged for the theme look."""
    if not colors or not sheet:
        return sheet
    swapper = _swapper(colors)
    if "{" not in sheet:
        return _restyle_block(sheet, colors, swapper)    # a widget's own declarations
    return _BLOCK.sub(lambda m: _restyle_block(m.group(0), colors, swapper), sheet)


def apply_look(root, colors, keep=()):
    """`root` and everything in it restyled for `colors` (look_colors),
    from each widget's style as its code set it, and the icons of the
    buttons marked with ICON_PROPERTY tinted to the look's text. Widgets
    in `keep`, and what is in them, are left alone."""
    if root is None:
        return
    for widget in [root, *root.findChildren(QWidget)]:
        if any(widget is k or k.isAncestorOf(widget) for k in keep):
            continue
        current = ui_density.own_stylesheet(widget)
        base, applied = widget.property(_BASE_STYLE), widget.property(_LOOK_STYLE)
        if base is None or current != applied:
            # First time, or the code set another style since: take it.
            if not current and base is None:
                continue
            base = current
            widget.setProperty(_BASE_STYLE, base)
        wanted = restyle(base, colors)
        if wanted != current:
            # Unraised: the Desktop layout's helper raises it again, from
            # this one.
            widget.setStyleSheet(wanted)
        widget.setProperty(_LOOK_STYLE, wanted)
        name = widget.property(ICON_PROPERTY)
        if name:
            widget.setIcon(look_icon(name, colors, widget.iconSize().width()))


def tinted_icon(name, color, size):
    """Icon file `name` in one flat `color`, `size` px square (sharp on a
    high-density screen)."""
    app = QApplication.instance()
    ratio = app.devicePixelRatio() if app is not None else 1.0
    pixmap = QPixmap(QSize(size, size) * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    source = _icon(name)
    if source is not None:
        painter = QPainter(pixmap)
        source.paint(painter, 0, 0, size, size)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(0, 0, size, size, QColor(color))
        painter.end()
    return QIcon(pixmap)


def look_icon(name, colors, size):
    """The icon `name` for a button in the look: the theme's icon for the
    theme look; else the look's text colour, and the theme's icon when the
    button is checked (it sits on the accent then)."""
    themed = _icon(name) or QIcon()
    color = text_color(colors)
    if not color:
        return themed
    size = max(1, size)
    tinted = tinted_icon(name, color, size)
    both = QIcon()
    for mode in (QIcon.Normal, QIcon.Active):
        both.addPixmap(tinted.pixmap(QSize(size, size)), mode, QIcon.Off)
        both.addPixmap(themed.pixmap(QSize(size, size)), mode, QIcon.On)
    return both

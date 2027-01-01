# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The look of everything floating over the Design 3D view (Settings >
Design > Viewport > Panel Colour): the sketch / feature panel, a
dimension's value box, the view and navigation bars, the status and
cursor labels, and the corner tools (Export STEP, Nodes).

The widgets are built with the theme's styles as usual; a look other than
"theme" rewrites their stylesheets, swapping the theme's neutral colours
(panel, buttons, border, texts) for the look's (theme.CAD_PANEL_LOOKS).
Nothing is built twice for it.
"""

import re

from PySide6.QtWidgets import QWidget

from cnc_ui import design_view_config
from cnc_ui import theme

try:
    # The style a widget's code gave it, before the Desktop layout raised
    # its small fonts (app 1.0.1+). Restyling the raised one brought the
    # theme's colours back at once: the helper redoes the style from its
    # own copy.
    from cnc_ui.ui_density import own_stylesheet as _own_stylesheet
except ImportError:                     # an older app: no such helper
    def _own_stylesheet(widget):
        return widget.styleSheet()
from cnc_ui.theme import (
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    CAD_PANEL_LOOKS,
    PANEL_BG,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
)

_BLOCK = re.compile(r"\{[^{}]*\}")
# A background's colour: a hex code or a colour's name ("white"), not
# "transparent" / "none" (nothing to keep).
_BACKGROUND = re.compile(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,8}\b|[a-zA-Z]+\b)")
_NO_COLOR = ("transparent", "none", "qlineargradient", "qradialgradient")
_BASE_STYLE = "lyemnaBaseStyle"
_LOOK_STYLE = "lyemnaLookStyle"


def look_colors(look):
    """Theme colour -> the look's, for `look` (design_view_config.PANEL_LOOKS):
    empty for "theme" (the widgets as built). Lower case keys."""
    colors = CAD_PANEL_LOOKS.get(look)
    if not colors:
        return {}
    roles = ((PANEL_BG, "panel_bg"), (BUTTON_BG, "button_bg"), (BUTTON_HOVER, "button_hover"), (BORDER, "border"),
             (TEXT_COLOR, "text"), (TEXT_STRONG, "text_strong"), (TEXT_MUTED, "text_muted"),
             # Fields and buttons greyed out (a value worked out, not typed).
             (getattr(theme, "DISABLED_BG", None), "disabled_bg"),
             (getattr(theme, "DISABLED_TEXT", None), "disabled_text"),
             (getattr(theme, "DISABLED_BORDER", None), "disabled_border"))
    out = {}
    for theme_color, role in roles:
        # The first role wins when a theme gives two the same colour.
        if theme_color and role in colors:
            out.setdefault(theme_color.lower(), colors[role])
    return out


def _swapper(colors):
    """A pattern for the theme colours in `colors`, hex codes and names
    alike (the Blue theme's strong text is "white"), each whole: #fff
    doesn't match inside #ffffff, "white" not inside "whitesmoke"."""
    keys = sorted(colors, key=len, reverse=True)
    return re.compile(r"(?<![\w#-])(?:" + "|".join(re.escape(k) for k in keys) + r")(?![\w-])", re.IGNORECASE)


def saved_colors():
    """look_colors of the saved Panel Colour."""
    return look_colors(design_view_config.load()["panel_look"])


def _restyle_block(text, colors):
    # A rule on a coloured background (the accent, Play, Stop, a checked
    # toggle: one the look doesn't swap) keeps its text colour, so white
    # text on green stays white.
    if any(b.lower() not in colors and b.lower() not in _NO_COLOR for b in _BACKGROUND.findall(text)):
        return text
    return _swapper(colors).sub(lambda m: colors.get(m.group(0).lower(), m.group(0)), text)


def restyle(sheet, colors):
    """`sheet` with the theme's neutral colours swapped for the look's
    (`colors`: look_colors), rule by rule."""
    if not colors or not sheet:
        return sheet
    if "{" not in sheet:
        return _restyle_block(sheet, colors)     # a widget's own declarations
    return _BLOCK.sub(lambda m: _restyle_block(m.group(0), colors), sheet)


def apply_look(root, colors, keep=()):
    """`root` and everything in it restyled for `colors` (look_colors),
    from each widget's style as the code set it: kept on the widget, and
    taken again when the code has set another since. The widgets in
    `keep`, and what is in them, stay as built."""
    if root is None:
        return
    for widget in [root, *root.findChildren(QWidget)]:
        if any(widget is k or k.isAncestorOf(widget) for k in keep):
            continue
        current = _own_stylesheet(widget)
        base, applied = widget.property(_BASE_STYLE), widget.property(_LOOK_STYLE)
        if base is None or current != applied:
            if not current and base is None:
                continue
            base = current
            widget.setProperty(_BASE_STYLE, base)
        wanted = restyle(base, colors)
        if wanted != current:
            widget.setStyleSheet(wanted)
        widget.setProperty(_LOOK_STYLE, wanted)

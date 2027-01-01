# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Desktop density: the whole UI smaller, for a mouse instead of a finger
(Settings > Interface > Screen layout > Desktop).

The widgets are sized for touch (buttons about 34-40 px tall, 11 pt
text), in some 320 places, many of them icons and labels placed by hand
inside their button. Qt's own global scale (QT_SCALE_FACTOR, set before
the QApplication is made) shrinks all of that together: sizes, positions
set in code, icons, what widgets paint, the 3D view. So the Desktop
layout runs the app at SCALE.

A first version shrank each widget's sizes and stylesheet as it was
polished instead: labels placed by hand, and sizes the code set again
later, stayed big and were cut off (bottom panel, Home and zero
buttons). The global scale has no such gaps; its price is that it can't
change while the app runs, so choosing or leaving Desktop applies at the
next start.

Text shrinks with everything else, which makes the small captions (8-12
px) hard to read. _TextFloor keeps every font at least MIN_TEXT_PX on the
screen, never larger than it is in the touch layouts (raised as the code
sets a widget's stylesheet or font, before Qt sees it).

The operator's UI zoom (Ctrl + / -, interface_config.load_zoom) goes into
the same scale: the run's scale is Desktop's SCALE (or 1) x the zoom.

The scale is decided once, from the saved layout and zoom, by
configure_environment() (main.py, before the QApplication), and read back
with scale() / active(): from the environment, so it holds for the
modules a theme change reloads too.
"""

import math
import os
import re
from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QWidget

# The Desktop layout at 0.8: a 40 px touch button is 32 px on the screen.
SCALE = 0.8
# No text smaller than this on the screen (device px), as the touch
# layouts' smallest captions (11 px).
MIN_TEXT_PX = 11

_ENV_QT = "QT_SCALE_FACTOR"
# Ours: the run's whole scale (Desktop x zoom), and whether it is the
# Desktop layout. A scale someone set by hand for Qt isn't taken for ours.
_ENV_SCALE = "LYEMNA_UI_SCALE"
_ENV_DESKTOP = "LYEMNA_DESKTOP"
_ENV_LOCKED = "LYEMNA_SCALE_LOCKED"
_MIN_SCALE, _MAX_SCALE = 0.4, 1.5

# Marks a stylesheet already done, so one read back and set again is
# never raised twice.
_MARK = "/*lyemna-text*/"
_APP_ATTR = "_lyemna_text_floor"

_FONT_DECLARATION = re.compile(r"(\bfont(?:-size)?)(\s*:\s*)([^;{}]+)", re.IGNORECASE)
_FONT_LENGTH = re.compile(r"(?<![\w.#-])(\d+(?:\.\d+)?)(px|pt)\b")


def scale_for(layout, zoom):
    """The UI scale for `layout` and `zoom` (percent): Desktop's SCALE (or
    1) x the zoom, within _MIN_SCALE.._MAX_SCALE. A bad zoom is 100 %."""
    try:
        zoom = float(zoom)
    except (TypeError, ValueError):
        zoom = 100.0
    if not math.isfinite(zoom):
        zoom = 100.0
    run_scale = (SCALE if layout == "desktop" else 1.0) * zoom / 100
    return max(_MIN_SCALE, min(_MAX_SCALE, run_scale))


def _record(layout, run_scale, environ):
    """Our markers, and Qt's own variable so a restart starts the same."""
    for key in (_ENV_SCALE, _ENV_DESKTOP):
        environ.pop(key, None)
    if layout == "desktop":
        environ[_ENV_DESKTOP] = "1"
    if run_scale == 1.0:
        environ.pop(_ENV_QT, None)
        return
    environ[_ENV_QT] = f"{run_scale:g}"
    environ[_ENV_SCALE] = f"{run_scale:g}"


def configure_environment(layout, zoom=100, environ=None):
    """Set Qt's scale for `layout` (the saved screen layout) and `zoom`
    (percent, interface_config.load_zoom); call before the QApplication
    is made. A QT_SCALE_FACTOR already set (by the operator or a launcher)
    is left alone, the app runs at that size and the zoom is locked
    (zoom_locked). Returns the run's scale."""
    environ = os.environ if environ is None else environ
    # Ours from the run that restarted this one (Restart now hands its
    # environment on): not one set by hand, so the new zoom applies.
    if _ENV_SCALE in environ and environ.get(_ENV_QT) == environ[_ENV_SCALE]:
        environ.pop(_ENV_QT)
    for key in (_ENV_SCALE, _ENV_DESKTOP, _ENV_LOCKED):
        environ.pop(key, None)
    if _ENV_QT in environ:
        environ[_ENV_LOCKED] = "1"
        return 1.0
    run_scale = scale_for(layout, zoom)
    _record(layout, run_scale, environ)
    return run_scale


def zoom_locked(environ=None):
    """QT_SCALE_FACTOR was set by hand: the zoom and Desktop's size don't
    change this run's scale."""
    environ = os.environ if environ is None else environ
    return environ.get(_ENV_LOCKED) == "1"


def scale(environ=None):
    """The scale this run started with (Desktop x zoom); 1.0 when none was
    set (or the value is not a sane number)."""
    environ = os.environ if environ is None else environ
    try:
        value = float(environ.get(_ENV_SCALE, "1"))
    except ValueError:
        return 1.0
    if not math.isfinite(value) or not _MIN_SCALE <= value <= _MAX_SCALE:
        return 1.0
    return value


def active(environ=None):
    """This run started in the Desktop layout's size."""
    environ = os.environ if environ is None else environ
    return environ.get(_ENV_DESKTOP) == "1"


def touch_px(value, environ=None):
    """`value` touch px, in this run's px, for something that keeps its
    touch size on the screen in Desktop (the tool rack's slots). The zoom
    still applies: a larger zoom makes it larger too."""
    return int(round(value / SCALE)) if active(environ) else value


def raised_text_px(size_px, run_scale):
    """A font of `size_px` (logical px) raised so it shows at least
    MIN_TEXT_PX on the screen at `run_scale`, but never larger than at
    full scale."""
    if run_scale >= 1.0 or size_px * run_scale >= MIN_TEXT_PX:
        return size_px
    return max(size_px, min(MIN_TEXT_PX / run_scale, size_px / run_scale))


@lru_cache(maxsize=2048)  # the same few hundred styles, set thousands of times
def raise_stylesheet_text(text, run_scale):
    """`text` with its small font sizes raised (raised_text_px), marked as
    done. Text already marked, or empty, comes back as it was."""
    if not text or _MARK in text or run_scale >= 1.0:
        return text

    def length(match):
        number = float(match.group(1))
        unit = match.group(2).lower()
        size_px = number * 4 / 3 if unit == "pt" else number
        raised = raised_text_px(size_px, run_scale)
        if raised == size_px:
            return match.group(0)
        return f"{int(math.ceil(raised))}px"

    def declaration(match):
        return match.group(1) + match.group(2) + _FONT_LENGTH.sub(length, match.group(3))

    return _FONT_DECLARATION.sub(declaration, text) + _MARK


_SOURCE_PROPERTY = "lyemnaTextSource"
_FONT_SOURCE_PROPERTY = "lyemnaFontSource"


def own_stylesheet(widget):
    """The stylesheet `widget`'s code gave it, before its small fonts were
    raised. Code that rewrites a widget's style (the 3D view's Panel
    Colour) starts from this one: setting a style derived from the raised
    one would bring the old style back, because the raised one is redone
    from this source at the next style change."""
    current = widget.styleSheet()
    if _MARK in current:
        source = widget.property(_SOURCE_PROPERTY)
        if isinstance(source, str):
            return source
    return current


def _floor_stylesheet(widget, run_scale):
    """`widget`'s stylesheet with its small fonts raised for `run_scale`,
    from the stylesheet the code gave it (kept as a property, so a later
    scale starts again from it, never from a raised one)."""
    current = widget.styleSheet()
    source = own_stylesheet(widget)
    if not source or (_MARK in current and source == current):
        return
    widget.setProperty(_SOURCE_PROPERTY, source)
    target = raise_stylesheet_text(source, run_scale)
    if target != current:
        _QT_SET_STYLE(widget, target)


def _raised_font(font, run_scale):
    """A copy of `font`, its size raised for `run_scale`."""
    raised = QFont(font)
    if font.pixelSize() > 0:
        raised.setPixelSize(int(math.ceil(raised_text_px(font.pixelSize(), run_scale))))
    elif font.pointSizeF() > 0:
        raised.setPointSizeF(raised_text_px(font.pointSizeF() * 4 / 3, run_scale) * 3 / 4)
    return raised


def _font_size(font):
    return font.pixelSize(), round(font.pointSizeF(), 2)


def _own_font(widget, font):
    """`font` at the size the code asked for: its own, or, when it is the
    raised font read back from the widget (font() changed and set again),
    the size before it was raised."""
    source = widget.property(_FONT_SOURCE_PROPERTY)
    if not isinstance(source, str) or _font_size(font) != _font_size(widget.font()):
        return font
    unit, _, value = source.partition(":")
    own = QFont(font)
    if unit == "px":
        own.setPixelSize(int(value))
    else:
        own.setPointSizeF(float(value))
    return own


def _set_floored_font(widget, font, run_scale):
    own = _own_font(widget, font)
    if own.pixelSize() > 0:
        widget.setProperty(_FONT_SOURCE_PROPERTY, f"px:{own.pixelSize()}")
    elif own.pointSizeF() > 0:
        widget.setProperty(_FONT_SOURCE_PROPERTY, f"pt:{own.pointSizeF()}")
    _QT_SET_FONT(widget, _raised_font(own, run_scale))


# Qt's own setters. Kept on the class, because a theme change may load this
# module again while the raising ones below are in place: taking those for
# Qt's would raise through two of them.
_QT_SET_STYLE = getattr(QWidget, "_lyemna_qt_set_style", QWidget.setStyleSheet)
_QT_SET_FONT = getattr(QWidget, "_lyemna_qt_set_font", QWidget.setFont)
QWidget._lyemna_qt_set_style = _QT_SET_STYLE
QWidget._lyemna_qt_set_font = _QT_SET_FONT


class _TextFloor:
    """Raises small fonts as the code sets them: below scale 1,
    QWidget.setStyleSheet and setFont (which every widget inherits) raise
    the text before Qt sees it. The sizes the code gave are kept as
    properties, so another scale starts again from them.

    It was an application event filter restyling each widget once Qt had
    styled it. Every widget was styled twice, and every event of the app
    went through Python: 10 of the 17 seconds to the first picture on the
    Pi. Restyling from inside Qt's own setStyleSheet also crashed. Raising
    first needs neither."""

    def __init__(self):
        self.scale = 1.0

    def set_scale(self, app, run_scale):
        """A new scale: every widget's text again for it, and the raising
        setters in place (below 1) or Qt's own back."""
        self.scale = run_scale
        if run_scale < 1.0:
            QWidget.setStyleSheet = self._style_setter()
            QWidget.setFont = self._font_setter()
        else:
            QWidget.setStyleSheet = _QT_SET_STYLE
            QWidget.setFont = _QT_SET_FONT
        for widget in app.allWidgets():
            if widget.property(_FONT_SOURCE_PROPERTY) is not None or (
                run_scale < 1.0 and widget.testAttribute(Qt.WA_SetFont)
            ):
                _set_floored_font(widget, widget.font(), run_scale)
            if run_scale < 1.0 or widget.property(_SOURCE_PROPERTY) is not None:
                _floor_stylesheet(widget, run_scale)

    def _style_setter(self):
        def setStyleSheet(widget, styleSheet):  # noqa: N802, N803 - Qt's names
            if styleSheet and _MARK in styleSheet:
                # Read back from the widget, maybe with rules added (the 3D
                # view's button bars): what the code gave, plus the rules.
                current = widget.styleSheet()
                if current:
                    styleSheet = styleSheet.replace(current, own_stylesheet(widget))
                styleSheet = styleSheet.replace(_MARK, "")
            if styleSheet:
                widget.setProperty(_SOURCE_PROPERTY, styleSheet)
                styleSheet = raise_stylesheet_text(styleSheet, self.scale)
            _QT_SET_STYLE(widget, styleSheet)
        return setStyleSheet

    def _font_setter(self):
        def setFont(widget, font):  # noqa: N802 - Qt's name
            # Qt takes a family name or a QFont.
            _set_floored_font(widget, QFont(font), self.scale)
        return setFont


def install(app=None):
    """Keep small text readable at the run's scale (set once, at start).
    Once per application: it outlives the UI rebuilds."""
    app = app or QApplication.instance()
    if app is None or getattr(app, _APP_ATTR, None) is not None:
        return
    floor = _TextFloor()
    setattr(app, _APP_ATTR, floor)
    if scale() < 1.0:
        floor.set_scale(app, scale())

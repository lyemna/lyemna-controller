# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tooltips with the halui pin / G-code of a controller button (hal_hints.py).

`tag(widget, key, axis=None)` marks a button and installs one shared
HalHintFilter on it, which adds the hint under the widget's own tooltip when
it shows, while HAL commands is on (interface_config.load_hal_commands, read
when the tooltip shows, so the HAL section's switch applies at once,
without rebuilding the UI). Untagged widgets and the switch off: Qt's own
tooltip, unchanged.

On the tagged buttons only, not on the application: an app-wide Python
filter sees every event of the app (about 100 000 while the UI is built,
0.7 s on the Pi). A tooltip event that a child label doesn't take goes up
to its parents, and their filters see it on the way.
"""

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from .. import hal_hints, interface_config

PROPERTY = "lyemnaHalHint"
# The shared filter is kept on the QApplication: this module is reloaded at
# a theme change, and widgets made before and after must share one.
_APP_ATTR = "_lyemna_hal_hint_filter"


def tag(widget, key, axis=None):
    """Mark `widget` as the UI button for hal_hints key `key`."""
    if key not in hal_hints.KEYS:
        raise ValueError(f"unknown HAL hint: {key!r}")
    widget.setProperty(PROPERTY, f"{key}|{axis or ''}")
    widget.installEventFilter(shared_filter())
    return widget


def shared_filter():
    """The one HalHintFilter the tagged widgets share."""
    app = QApplication.instance()
    filt = getattr(app, _APP_ATTR, None)
    if filt is None:
        filt = HalHintFilter(app)
        setattr(app, _APP_ATTR, filt)
    return filt


def hint_for(widget):
    """The tooltip `widget` shows with HAL commands on, or None when it isn't tagged."""
    value = widget.property(PROPERTY)
    if not value:
        return None
    key, _sep, axis = str(value).partition("|")
    return hal_hints.with_hint(widget.toolTip(), key, axis or None)


class HalHintFilter(QObject):
    def __init__(self, parent=None, enabled=interface_config.load_hal_commands):
        super().__init__(parent)
        self._enabled = enabled

    def eventFilter(self, obj, event):
        if event.type() != QEvent.ToolTip or not isinstance(obj, QWidget):
            return False
        # A child label inside a button (icon, caption) stands for the button.
        widget = obj
        while widget is not None and not widget.property(PROPERTY):
            widget = widget.parentWidget() if not widget.isWindow() else None
        if widget is None or not self._enabled():
            return False
        QToolTip.showText(event.globalPos(), hint_for(widget), obj)
        return True

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The part designer's current design, for whoever follows it (plugins
with the `design` permission, through plugins/api.DesignApi).

It lives with the machine side (main window __init__), not in the page:
the Design page is rebuilt (and its module reloaded) on a theme change,
while a plugin's connection to `changed` must stay.
"""

import copy

from PySide6.QtCore import QObject, Signal


class DesignFeed(QObject):
    changed = Signal(object)    # the design as design.to_dict (a copy)
    # A plugin's new 3D features (list): the Design page applies them as an
    # edit of its design (undo / redo, saved with it).
    model3dRequested = Signal(object)
    base3dRequested = Signal(str)       # "empty" or "design"
    # 2D (the drawing and the values) or 3D (a plugin's view and panel),
    # asked for by the 2D | 3D switch of either panel.
    viewRequested = Signal(bool)
    # Undo / Redo asked for by a plugin ("undo" or "redo"): the Design
    # page steps its own history (the one its buttons use).
    historyRequested = Signal(str)
    # What the page's history allows now: (can undo, can redo).
    historyChanged = Signal(bool, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._latest = None
        self._history = (False, False)

    def publish(self, design_dict):
        """The page's design after a change; only real changes go out."""
        if design_dict == self._latest:
            return
        self._latest = copy.deepcopy(design_dict)
        self.changed.emit(copy.deepcopy(design_dict))

    def request_model3d(self, model3d):
        self.model3dRequested.emit(copy.deepcopy(model3d))

    def request_base3d(self, base):
        self.base3dRequested.emit(base)

    def request_view(self, show_3d):
        self.viewRequested.emit(bool(show_3d))

    def request_history(self, step):
        if step in ("undo", "redo"):
            self.historyRequested.emit(step)

    def set_history(self, can_undo, can_redo):
        """The page's Undo / Redo state after a change; only real changes
        go out."""
        state = (bool(can_undo), bool(can_redo))
        if state != self._history:
            self._history = state
            self.historyChanged.emit(*state)

    def history(self):
        """(can undo, can redo) on the Design page."""
        return self._history

    def latest(self):
        """A copy of the current design (design.to_dict), or None."""
        return copy.deepcopy(self._latest)

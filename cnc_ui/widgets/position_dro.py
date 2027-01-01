# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Current-position DRO: a Zero (touch-off) button per axis over Machine /
Workspace / DTG value rows. Self-contained - bind() it to a LinuxCNCBridge
and it keeps itself up to date, so it can be placed on any page.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton

from ..qt_util import connect_while
from ..theme import (
    APP_BG,
    AXIS_X_COLOR,
    AXIS_Y_COLOR,
    AXIS_Z_COLOR,
    BUTTON_STYLE,
    TEXT_COLOR,
)
from .dro import EditableAxisValue, build_axis_value_row
from .hal_hint_filter import tag as hal_tag

# Extra (non-X/Y/Z) axis columns, hidden until the bridge reports them as
# configured. They use TEXT_COLOR: there's no established A/B/C axis color.
EXTRA_AXES = ("A", "B", "C")
_ALL_AXES = ("X", "Y", "Z") + EXTRA_AXES
_AXIS_COLORS = {
    "X": AXIS_X_COLOR, "Y": AXIS_Y_COLOR, "Z": AXIS_Z_COLOR,
    "A": TEXT_COLOR, "B": TEXT_COLOR, "C": TEXT_COLOR,
}


class PositionDRO(QFrame):
    """"Machine" is the raw machine position (machinePositionChanged),
    "Workspace" the position in the active work offset (positionChanged)
    and "DTG" distance-to-go (coordinatesChanged)."""

    ROWS = ("Machine", "Workspace", "DTG")
    _VALUE_FONT_SIZE = 20
    _NAME_FONT_SIZE = 14
    _ZERO_BUTTON_SIZE = (64, 50)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"QFrame {{ background: {APP_BG}; }}")

        layout = QGridLayout(self)
        layout.setContentsMargins(20, 8, 8, 8)
        layout.setVerticalSpacing(1)
        layout.setHorizontalSpacing(2)

        self._zero_buttons = {}
        for col, axis in enumerate(_ALL_AXES, start=1):
            btn = self._build_zero_button(axis, _AXIS_COLORS[axis])
            self._zero_buttons[axis] = btn
            # Right-aligned, like the values under it: the button and the
            # numbers end at the same edge.
            layout.addWidget(btn, 0, col, Qt.AlignRight)
            btn.setVisible(axis not in EXTRA_AXES)

        self._rows = {}
        for row_index, row_label in enumerate(self.ROWS, start=1):
            name_label = QLabel(row_label)
            # The numbers' font, smaller: the values stay what the eye
            # finds first, and a row still reads as one line.
            name_label.setStyleSheet(
                f"color: {TEXT_COLOR}; font-weight: 700; font-size: {self._NAME_FONT_SIZE}px; "
                f"font-family: {EditableAxisValue._NUMERIC_FONT_FAMILY};"
            )
            layout.addWidget(name_label, row_index, 0)

            values = build_axis_value_row(
                _AXIS_COLORS, TEXT_COLOR, font_size=self._VALUE_FONT_SIZE, align_right=True,
            )
            for col, axis in enumerate(_ALL_AXES, start=1):
                layout.addWidget(values[axis], row_index, col)
                values[axis].setVisible(axis not in EXTRA_AXES)
            self._rows[row_label] = values

        # Row names stay at the left edge, the axes at the right: spare
        # width goes to the name column, not between the axes.
        layout.setColumnStretch(0, 1)

    def _build_zero_button(self, axis, color):
        # The axis letter (colored, top-right) doubles as the column header;
        # clicking touches off that axis in the active work offset.
        w, h = self._ZERO_BUTTON_SIZE
        btn = QPushButton()
        btn.setStyleSheet(BUTTON_STYLE)
        btn.setFixedSize(w, h)
        btn.setToolTip(f"Zero {axis} (touch off in the active workspace)")
        hal_tag(btn, "zero", axis)

        letter = QLabel(axis, btn)
        letter.setAlignment(Qt.AlignRight | Qt.AlignTop)
        letter.setStyleSheet(
            f"color: {color}; font-weight: 800; font-size: 20px; background: transparent;"
        )
        letter.setGeometry(0, 2, w - 12, 35)

        caption = QLabel("Zero", btn)
        caption.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 11px; background: transparent;")
        caption.setGeometry(8, h - 18, w - 12, 14)
        return btn

    def bind(self, bridge, zero=True):
        """Keep the rows up to date from `bridge`. `zero` False hides the
        Zero buttons (a plugin's DRO without the "mdi" permission: a
        touch-off writes the work offset)."""
        self._zero_allowed = bool(zero)
        for axis, btn in self._zero_buttons.items():
            if zero:
                btn.clicked.connect(lambda _checked=False, a=axis: bridge.zero_axis(a))
            else:
                btn.hide()
        connect_while(bridge.machinePositionChanged, self, self._row_setter("Machine"))
        connect_while(bridge.positionChanged, self, self._row_setter("Workspace"))
        bridge.coordinatesChanged.connect(self._set_dtg)
        bridge.extraPositionChanged.connect(self._set_extra_position)
        bridge.axesChanged.connect(self.set_axes)

    def set_axes(self, axes):
        """Show the A/B/C columns only for axes the machine has."""
        for axis in EXTRA_AXES:
            visible = axis in axes
            self._zero_buttons[axis].setVisible(visible and getattr(self, "_zero_allowed", True))
            for values in self._rows.values():
                values[axis].setVisible(visible)

    def _row_setter(self, row_label):
        values = self._rows[row_label]

        def handler(x, y, z):
            for axis, value in zip(("X", "Y", "Z"), (x, y, z)):
                values[axis].set_value(value)

        return handler

    def _set_dtg(self, dtg, _g5x, _g92, _tool):
        for axis, value in zip(("X", "Y", "Z"), dtg):
            self._rows["DTG"][axis].set_value(value)

    def _set_extra_position(self, axis, value):
        # A/B/C have no separate work offset here, so one value drives both
        # rows; DTG has no extra-axis data and stays at 0.
        if axis not in EXTRA_AXES:
            return
        for row_label in ("Machine", "Workspace"):
            self._rows[row_label][axis].set_value(value)

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A DRO axis value: a formatted, read-only numeric readout.

Shared by machine_panel.py's position readout and viewport3d.py's on-canvas
overlay, so both show the same monospaced/tabular-style numeric formatting.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class EditableAxisValue(QWidget):
    """Shows a formatted number; call set_value() to update it."""

    # Monospaced/tabular-style stack so digits line up like a real
    # numeric readout instead of a proportional font shifting width as
    # the value changes.
    _NUMERIC_FONT_FAMILY = "'Consolas', 'DejaVu Sans Mono', monospace"

    def __init__(
        self, color, font_size=22, parent=None, value_color=None, align_left=False,
        reserve_digits=3, align_right=False,
    ):
        super().__init__(parent)
        self._value = 0.0

        # `color` still marks this axis (kept for callers that only pass
        # one color and want it applied to the number); `value_color` is
        # the number's own text color, defaulting to `color` for callers
        # that want the number itself colored too (e.g. the viewport
        # overlay).
        if value_color is None:
            value_color = color

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._label = QLabel("0.000")
        # This widget reserves a fixed minimum width up front (see below)
        # so short values like "0.000" don't shrink the layout. Centered
        # is right for a value stacked under its own letter (e.g.
        # machine_panel.py's Current Position readout); align_left=True
        # is for a value that sits inline right after a "X:"-style label,
        # where centering the reserved width would show as a visible gap
        # between the label and the value instead of them sitting flush.
        # align_right=True lines the value's end up with something above
        # it that's right-aligned in the same column (position_dro.py's
        # Zero buttons).
        if align_left:
            alignment = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        elif align_right:
            alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            alignment = Qt.AlignmentFlag.AlignCenter
        self._label.setAlignment(alignment)
        self._label.setStyleSheet(
            f"color: {value_color}; font-size: {font_size}px; font-weight: 700; "
            f"font-family: {self._NUMERIC_FONT_FAMILY};"
        )
        # Reserve width for the widest realistic reading up front (a
        # negative value with `reserve_digits` integer digits) so the
        # label never has to shrink/clip when a tightly-spaced layout
        # (e.g. the DRO's letter+value pairs) gives it no slack to grow
        # into as digits change - a plain QLabel has no minimum width of
        # its own. Callers packing several of these side by side (e.g.
        # the viewport DRO's X/Y/Z groups) can pass a smaller
        # reserve_digits to keep that reserved slack from reading as a
        # gap between columns, as long as their real value range fits.
        # Built from an explicit QFont matching the stylesheet's family/
        # size rather than self._label.font(), since a QSS style isn't
        # reflected there until the stylesheet has actually been applied.
        metrics_font = QFont(self._NUMERIC_FONT_FAMILY.split(",")[0].strip(" '\""))
        metrics_font.setPixelSize(font_size)
        metrics_font.setBold(True)
        metrics = QFontMetrics(metrics_font)
        widest = "-" + "0" * reserve_digits + ".000"
        self._label.setMinimumWidth(metrics.horizontalAdvance(widest))
        layout.addWidget(self._label)

    def set_value(self, value):
        self._value = value
        self._label.setText(f"{value:.3f}")


def build_axis_value_row(axis_colors, value_color, **kwargs):
    """Builds one EditableAxisValue per axis in axis_colors (e.g.
    {"X": ..., "Y": ..., "Z": ...} or with extra axes like "A"/"C"
    added), each colored per axis_colors, and returns them keyed the
    same way.

    Factors out the "one value widget per axis, same styling, collected
    into a dict" pattern that both machine_panel.py's Current Position
    rows and viewport3d.py's on-canvas DRO rows build independently.
    Extra keyword arguments (font_size, align_left, reserve_digits, ...)
    are forwarded to each EditableAxisValue as-is.
    """
    return {
        axis: EditableAxisValue(color, value_color=value_color, **kwargs)
        for axis, color in axis_colors.items()
    }

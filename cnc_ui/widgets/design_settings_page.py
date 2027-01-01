# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings > Design: the Design section's 3D view (design_view_config).
One tab today, Viewport: the sketch lines' colour and thickness, the
dimensions' colour and text size, and where the Model / Sketch toolbar
goes. Shown, then saved (and the Design view told) at Save;
Close drops the changes, as the other pages."""

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import design_view_config as config
from ..theme import (
    BORDER,
    BUTTON_STYLE,
    CAD_DIMENSION_COLORS,
    CAD_SKETCH_COLORS,
    COMBO_STYLE,
    TAB_STYLE,
    TEXT_COLOR,
)

_SWATCH = QSize(18, 18)


def _swatch(color):
    """A small square of `color` with a border, for a choice in a list."""
    pixmap = QPixmap(_SWATCH)
    pixmap.fill(QColor(BORDER))
    inner = QPixmap(_SWATCH.width() - 2, _SWATCH.height() - 2)
    inner.fill(QColor(color))
    painter = QPainter(pixmap)
    painter.drawPixmap(1, 1, inner)
    painter.end()
    return QIcon(pixmap)


class DesignSettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(TAB_STYLE)
        self._tabs.addTab(self._build_viewport_tab(), "Viewport")
        root.addWidget(self._tabs)
        self.revert()

    def _combo(self, choices, icons=None):
        combo = QComboBox()
        combo.setStyleSheet(COMBO_STYLE)
        combo.setMinimumHeight(34)
        combo.setIconSize(_SWATCH)
        for key, label in choices:
            if icons and key in icons:
                combo.addItem(_swatch(icons[key]), label, key)
            else:
                combo.addItem(label, key)
        return combo

    def _build_viewport_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        intro = QLabel(
            "How the Design section's 3D view looks: the sketch lines and dimensions, the properties "
            "panel's colour, and where the Model / Sketch toolbar goes. The colour of the "
            "buttons over the view is in Theme › 3D View Panels. Applied at Save."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        layout.addWidget(intro)
        layout.addSpacing(4)

        form = QFormLayout()
        form.setSpacing(10)
        # The panels' colour is Settings > Theme > 3D View Panels (one
        # choice for the machine view and this one); kept as it is here.
        self._panel_look = config.DEFAULTS["panel_look"]
        self._sketch_color = self._combo(config.SKETCH_COLORS, CAD_SKETCH_COLORS)
        self._sketch_color.setToolTip("The lines and points of a sketch, over the grid and over the part")
        form.addRow("Sketch Colour", self._sketch_color)
        self._sketch_px = QDoubleSpinBox()
        self._sketch_px.setRange(config.SKETCH_PX_MIN, config.SKETCH_PX_MAX)
        self._sketch_px.setSingleStep(0.5)
        self._sketch_px.setDecimals(1)
        self._sketch_px.setSuffix(" px")
        self._sketch_px.setMinimumHeight(34)
        self._sketch_px.setStyleSheet(COMBO_STYLE.replace("QComboBox", "QDoubleSpinBox"))
        form.addRow("Sketch Line Thickness", self._sketch_px)
        self._dim_color = self._combo(config.DIMENSION_COLORS, CAD_DIMENSION_COLORS)
        form.addRow("Dimension Colour", self._dim_color)
        self._dim_px = QSpinBox()
        self._dim_px.setRange(config.TEXT_PX_MIN, config.TEXT_PX_MAX)
        self._dim_px.setSuffix(" px")
        self._dim_px.setMinimumHeight(34)
        self._dim_px.setStyleSheet(COMBO_STYLE.replace("QComboBox", "QSpinBox"))
        form.addRow("Dimension Text Size", self._dim_px)
        self._toolbar = self._combo(config.TOOLBAR_PLACES)
        form.addRow("Toolbar", self._toolbar)
        # The floating properties panel (Sketch1, Extrude...): theme or white.
        self._properties = self._combo(config.PROPERTIES_LOOKS)
        self._properties.setToolTip("The panel over the 3D view with a sketch's options and a feature's values")
        form.addRow("Properties Panel", self._properties)
        layout.addLayout(form)
        layout.addStretch(1)

        reset = QPushButton("Reset to Defaults")
        reset.setStyleSheet(BUTTON_STYLE)
        reset.setMinimumHeight(36)
        reset.clicked.connect(self.reset_to_defaults)
        layout.addWidget(reset)
        return tab

    # -- values -------------------------------------------------------------------

    def _show(self, values):
        values = config.clean(values)
        self._panel_look = values["panel_look"]
        for combo, key in ((self._sketch_color, "sketch_color"), (self._dim_color, "dimension_color"), (self._toolbar, "toolbar_place"),
                           (self._properties, "properties_look")):
            index = combo.findData(values[key])
            combo.setCurrentIndex(index if index >= 0 else 0)
        self._sketch_px.setValue(values["sketch_line_px"])
        self._dim_px.setValue(values["dimension_text_px"])

    def values(self):
        return config.clean({
            "panel_look": self._panel_look,
            "sketch_color": self._sketch_color.currentData(),
            "sketch_line_px": self._sketch_px.value(),
            "dimension_color": self._dim_color.currentData(),
            "dimension_text_px": self._dim_px.value(),
            "toolbar_place": self._toolbar.currentData(),
            "properties_look": self._properties.currentData(),
        })

    def revert(self):
        """Drop unsaved changes (the dialog's Close, or opening it again)."""
        self._show(config.load())

    def reset_to_defaults(self):
        # Shown only; saved (and the Design view told) at Save.
        self._show(config.DEFAULTS)

    def save(self):
        """Save and tell the Design view, only when something changed: a
        save makes the plugin restyle its panels."""
        values = self.values()
        if values != config.load():
            config.save(values)
        return True

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings dialog > Theme: the interface theme (theme.PALETTES, the colours
of the whole controller), the colour of the panels over the 3D view
(viewport_config "panel_look", widgets/panel_look.py) and the on-screen
keyboard's colour variant (cnc_ui/keyboard_themes.py). The choices are
pending until the dialog's Save, which applies them: keyboardThemeChanged
recolours the keyboard, panelLookChanged restyles the 3D view's panels,
uiThemeChanged makes the main window rebuild the UI in the new theme."""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QLabel,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import design_view_config, keyboard_themes, theme, viewport_config
from ..design_view_config import PANEL_LOOKS
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    CAD_PANEL_LOOKS,
    PALETTE,
    DISABLED_TEXT,
    PLAY_GREEN,
    STOP_RED,
    TEXT_COLOR,
    TEXT_STRONG,
)
from .keyboard import keyboard_preview

_PREVIEW_WIDTH = 270
_COLUMNS = 3
_CARD_STYLE = (
    "QToolButton {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; border: 2px solid {BORDER}; "
    "border-radius: 6px; padding: 8px; font-size: 13px; font-weight: 600;"
    "}"
    f"QToolButton:hover {{ background-color: {BUTTON_HOVER}; }}"
    f"QToolButton:checked {{ border: 2px solid {ACCENT}; color: {TEXT_STRONG}; }}"
)


def interface_preview(palette, width):
    """A small picture of the controller's layout in `palette` (a
    theme.Palette): top bar, sidebar, 3D view with Play/Stop, the bottom
    panel with its section header, and the right column's buttons."""
    height = round(width * 0.5)
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)

    def box(x, y, w, h, color, radius=2):
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(x * width, y * height, w * width, h * height), radius, radius)

    box(0, 0, 1, 1, palette.app_bg, 6)
    box(0.02, 0.03, 0.96, 0.08, palette.panel_bg)            # top bar
    box(0.03, 0.045, 0.1, 0.05, palette.text)                # its logo strip
    for i in range(6):                                       # sidebar
        box(0.02, 0.15 + i * 0.13, 0.06, 0.11, palette.accent if i == 0 else palette.button_bg)
    box(0.1, 0.15, 0.44, 0.5, palette.app_bg)                # 3D view
    box(0.14, 0.32, 0.26, 0.012, palette.toolpath_feed)
    box(0.18, 0.42, 0.26, 0.012, palette.toolpath_feed)
    box(0.16, 0.56, 0.07, 0.06, PLAY_GREEN)
    box(0.24, 0.56, 0.07, 0.06, STOP_RED)
    box(0.1, 0.69, 0.44, 0.28, palette.panel_bg)             # bottom panel
    box(0.1, 0.69, 0.44, 0.06, palette.section_header_bg)
    for i in range(4):
        box(0.12 + i * 0.105, 0.8, 0.09, 0.12, palette.button_bg)
    box(0.57, 0.15, 0.41, 0.82, palette.panel_bg)            # right column
    for row in range(3):
        for col in range(4):
            accent = row == 0 and col == 1
            box(0.59 + col * 0.097, 0.2 + row * 0.13, 0.085, 0.1,
                palette.accent if accent else palette.button_bg)
    for i, w in enumerate((0.3, 0.22, 0.34)):                # text lines
        box(0.6, 0.62 + i * 0.07, w, 0.025, palette.text)
    painter.end()
    return pixmap


def panel_look_preview(look, width, palette=PALETTE):
    """A small picture of the 3D view in `palette` (the theme's view) with
    the view buttons and the Orbit / Pan / Zoom column in the Panel Colour
    `look`; View and the tool slots stay the theme's, as in the view."""
    colors = CAD_PANEL_LOOKS.get(look) or {
        "panel_bg": palette.panel_bg, "button_bg": palette.button_bg,
        "border": palette.border, "text": palette.text,
    }
    height = round(width * 0.5)
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    def box(x, y, w, h, color, radius=2, border=None):
        painter.setPen(QColor(border) if border else Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(x * width, y * height, w * width, h * height), radius, radius)

    box(0, 0, 1, 1, palette.app_bg, 6)                       # the 3D view
    for i in range(1, 6):                                    # its grid
        box(0.05, i * 0.16, 0.8, 0.006, palette.grid_major)
    box(0.25, 0.42, 0.4, 0.014, palette.toolpath_feed)       # a path
    box(0.3, 0.6, 0.3, 0.014, palette.toolpath_feed)
    button, border = colors["button_bg"], colors["border"]
    for i in range(4):                                       # Top / Front / Side / Perspective
        box(0.3 + i * 0.075, 0.05, 0.07, 0.11, palette.accent if i == 3 else button, 2,
            None if i == 3 else border)
    theme_button, theme_border = palette.button_bg, palette.border
    box(0.76, 0.05, 0.08, 0.11, theme_button, 2, theme_border)   # View (theme's)
    box(0.86, 0.05, 0.1, 0.11, theme_button, 2, theme_border)
    for i in range(3):                                       # Orbit / Pan / Zoom
        box(0.03, 0.3 + i * 0.12, 0.06, 0.11, palette.accent if i == 0 else button, 2,
            None if i == 0 else border)
    for i in range(5):                                       # tool slots (theme's)
        y = 0.22 + i * 0.14
        box(0.82, y, 0.15, 0.12, theme_button, 3, theme_border)
        box(0.89, y + 0.05, 0.06, 0.025, palette.text)       # "Tool n"
    painter.end()
    return pixmap


class ThemeSettingsPage(QWidget):
    keyboardThemeChanged = Signal(str)
    uiThemeChanged = Signal(str)
    # A new Panel Colour (a design_view_config.PANEL_LOOKS key) saved.
    panelLookChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("Theme")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        root.addWidget(scroll, stretch=1)
        body = QWidget()
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setSpacing(8)

        self._ui_group, self._ui_cards = self._add_section(
            "Interface",
            "Colours of the whole controller. Applied with Save (once no program is running).",
            [
                (name, interface_preview(palette, _PREVIEW_WIDTH))
                for name, palette in sorted(  # the default first
                    theme.PALETTES.items(), key=lambda item: item[0] != theme.DEFAULT_UI_THEME
                )
            ],
            theme.DEFAULT_UI_THEME,
        )
        self._body.addSpacing(8)
        # The bars and tool slots over the 3D views (the machine's and the
        # Design section's): the theme's colour, or a fixed one that stands
        # out over the scene.
        self._look_labels = dict(PANEL_LOOKS)
        self._look_group, look_cards = self._add_section(
            "3D View Panels",
            "Colour of the view and Orbit / Pan / Zoom buttons over the 3D views, and of the "
            "Design view's panels: White stands out on the dark themes, Dark on the White "
            "theme. Applied with Save.",
            [(label, panel_look_preview(key, _PREVIEW_WIDTH)) for key, label in PANEL_LOOKS],
            self._look_labels[viewport_config.DEFAULT_GLOBALS["panel_look"]],
        )
        # Cards by key (the label is only what the card shows).
        self._look_cards = {key: look_cards[label] for key, label in PANEL_LOOKS}
        self._body.addSpacing(8)
        keyboards = sorted(  # the default first
            keyboard_themes.THEMES.items(), key=lambda item: item[0] != keyboard_themes.DEFAULT_THEME
        )
        self._group, self._cards = self._add_section(
            "Keyboard",
            "Colours of the on-screen keyboard. Applied with Save.",
            [(name, keyboard_preview(kb, _PREVIEW_WIDTH)) for name, kb in keyboards],
            keyboard_themes.DEFAULT_THEME,
        )
        self._body.addStretch(1)
        scroll.setWidget(body)
        self.revert()

    def _add_section(self, title, hint_text, choices, default):
        """A heading, a hint and a grid of exclusive preview cards; returns
        (button group, {name: card})."""
        section = QLabel(title)
        section.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;")
        self._body.addWidget(section)
        hint = QLabel(hint_text)
        hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        hint.setWordWrap(True)
        self._body.addWidget(hint)

        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setSpacing(10)
        group = QButtonGroup(self)
        group.setExclusive(True)
        cards = {}
        for i, (name, preview) in enumerate(choices):
            card = QToolButton()
            card.setCheckable(True)
            card.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            card.setIcon(preview)
            card.setIconSize(QSize(preview.width(), preview.height()))
            label = f"{name} (default)" if name == default else name
            card.setText(label.replace("&", "&&"))  # a lone & would be a shortcut
            card.setStyleSheet(_CARD_STYLE)
            card.setFixedWidth(_PREVIEW_WIDTH + 24)
            group.addButton(card)
            grid.addWidget(card, i // _COLUMNS, i % _COLUMNS, Qt.AlignTop | Qt.AlignLeft)
            cards[name] = card
        grid.setColumnStretch(_COLUMNS, 1)
        self._body.addLayout(grid)
        return group, cards

    @staticmethod
    def _checked(cards, default):
        for name, card in cards.items():
            if card.isChecked():
                return name
        return default

    def selected(self):
        """The keyboard theme picked on the page."""
        return self._checked(self._cards, keyboard_themes.DEFAULT_THEME)

    def selected_ui_theme(self):
        return self._checked(self._ui_cards, theme.DEFAULT_UI_THEME)

    def selected_panel_look(self):
        """The Panel Colour picked on the page (a PANEL_LOOKS key)."""
        return self._checked(self._look_cards, viewport_config.DEFAULT_GLOBALS["panel_look"])

    def reset_to_defaults(self):
        """The default themes picked (applied with Save, like a choice)."""
        self._cards[keyboard_themes.DEFAULT_THEME].setChecked(True)
        self._ui_cards[theme.DEFAULT_UI_THEME].setChecked(True)
        self._look_cards[viewport_config.DEFAULT_GLOBALS["panel_look"]].setChecked(True)

    def revert(self):
        """Drop the pending choices and show the saved ones."""
        self._cards[keyboard_themes.load_theme_name()].setChecked(True)
        self._ui_cards[theme.load_ui_theme_name()].setChecked(True)
        self._look_cards[viewport_config.load_globals()["panel_look"]].setChecked(True)

    def save(self):
        name = self.selected()
        if name != keyboard_themes.load_theme_name():
            keyboard_themes.save_theme_name(name)
            self.keyboardThemeChanged.emit(name)
        look = viewport_config.clean_panel_look(self.selected_panel_look())
        if look != viewport_config.load_globals()["panel_look"]:
            viewport_config.save_globals({"panel_look": look})
            self.panelLookChanged.emit(look)
            design_view_config.panel_look_changed()     # the Design view too
        ui_name = self.selected_ui_theme()
        if ui_name != theme.load_ui_theme_name():
            theme.save_ui_theme_name(ui_name)
            self.uiThemeChanged.emit(ui_name)

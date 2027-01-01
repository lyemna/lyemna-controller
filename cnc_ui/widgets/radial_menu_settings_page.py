# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..radial_menu_config import load_pages, save_pages, reset_pages
from ..theme import BORDER, BUTTON_BG, BUTTON_HOVER, TEXT_COLOR
from .radial_menu import ACTIONS

_DIRECTIONS = [("top", "Top"), ("right", "Right"), ("bottom", "Bottom"), ("left", "Left")]

_GROUP_STYLE = (
    "QGroupBox {"
    f"color: {TEXT_COLOR}; font-weight: 600; "
    f"border: 1px solid {BORDER}; border-radius: 4px; "
    "margin-top: 14px; padding: 12px;"
    "}"
    "QGroupBox::title {"
    "subcontrol-origin: margin; left: 10px; padding: 0px 6px;"
    "}"
    f"QLabel {{ color: {TEXT_COLOR}; font-weight: 400; }}"
    "QLineEdit, QComboBox {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 6px;"
    "}"
    f"QLineEdit:hover, QComboBox:hover {{ background-color: {BUTTON_HOVER}; }}"
    "QComboBox QAbstractItemView {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"selection-background-color: {BUTTON_HOVER};"
    "}"
)


class RadialMenuSettingsPage(QWidget):
    """Configures the pages/segments of the viewport's "M" radial menu,
    persisted via QSettings (see radial_menu_config.py). Embedded as one
    page of SettingsDialog; call save() to persist pending edits.
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        self._pages = load_pages()
        self._page_widgets = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("Radial Menu")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)

        intro = QLabel(
            "Configure what each direction of the radial menu (M shortcut) "
            "does on every page. Click the center hub in the menu to cycle pages."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        root.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; }")
        root.addWidget(scroll, stretch=1)

        pages_container = QWidget()
        pages_layout = QVBoxLayout(pages_container)
        pages_layout.setContentsMargins(2, 2, 2, 2)
        pages_layout.setSpacing(16)
        scroll.setWidget(pages_container)

        for page_index, page in enumerate(self._pages):
            group = QGroupBox(page.get("name", f"Page {page_index + 1}"))
            group.setStyleSheet(_GROUP_STYLE)
            form = QFormLayout(group)
            form.setSpacing(10)
            form.setContentsMargins(12, 16, 12, 12)

            name_edit = QLineEdit(page.get("name", f"Page {page_index + 1}"))
            form.addRow("Page name", name_edit)

            direction_combos = {}
            for key, label in _DIRECTIONS:
                combo = QComboBox()
                for action_id, (action_label, _icon, _handler) in ACTIONS.items():
                    combo.addItem(action_label if action_id != "none" else "(none)", action_id)
                current = page.get(key, "none")
                idx = combo.findData(current)
                combo.setCurrentIndex(idx if idx >= 0 else 0)
                form.addRow(label, combo)
                direction_combos[key] = combo

            pages_layout.addWidget(group)
            self._page_widgets.append({"name": name_edit, **direction_combos})

        pages_layout.addStretch(1)

        # Reset to Default: under Settings' list of pages (settings_dialog).

    def _on_reset(self):
        self._pages = reset_pages()
        for page, widgets in zip(self._pages, self._page_widgets):
            widgets["name"].setText(page.get("name", ""))
            for key, _label in _DIRECTIONS:
                combo = widgets[key]
                idx = combo.findData(page.get(key, "none"))
                combo.setCurrentIndex(idx if idx >= 0 else 0)

    def save(self):
        pages = []
        for widgets in self._page_widgets:
            page = {"name": widgets["name"].text().strip() or "Page"}
            for key, _label in _DIRECTIONS:
                page[key] = widgets[key].currentData()
            pages.append(page)
        save_pages(pages)

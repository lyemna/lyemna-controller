# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A User Data control's ⋮ menu (Set value, Rename, Settings, Remove) and
its Settings window (group, colour, range): the same ones on its card in
the User Data tab (user_data_panel.py) and on its card in the Nodes view
(node_view.py)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton,
                               QWidget)

from cnc_ui import interface_config
from cnc_ui.theme import (ACCENT, APP_BG, BORDER, BUTTON_STYLE, MENU_STYLE, STATUS_HIGH, TEXT_COLOR, TEXT_STRONG,
                          USER_DATA_COLORS)
from cnc_ui.widgets.keyboard import OnScreenKeyboardWidget
from cnc_ui.widgets.message_dialog import FramelessDialog, dialog_button, title_label

from . import design_nodes as dn
from . import user_data as ud

_ROW = 36                       # px: a finger's row
_KEYS = {"slider": ("min", "max", "step"), "stepper": ("min", "max", "step"), "checkbox": ("off", "on")}


def value_text(value):
    return f"{value:g}" if isinstance(value, float) else str(value)


def color_of(control):
    """A control's colour ("#rrggbb"): the one picked, else the theme's."""
    index = control.get("color")
    return ACCENT if index is None else USER_DATA_COLORS[index][1]


class SettingsDialog(FramelessDialog):
    """A control's group, colour and range. `value`: the control changed,
    checked against the graph; the window stays open on a wrong one."""

    def __init__(self, parent, doc, controls, control):
        super().__init__(parent, "User Data settings")
        self._doc, self._control = doc, control
        self._groups = ud.groups(controls)
        self.value = None
        layout = self.panel_layout
        layout.addWidget(title_label(f"{control['label']}: settings"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        layout.addLayout(grid)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.group = self._field(control.get("group", ""))
        self.group.setPlaceholderText("No group")
        self.group.setMaxLength(ud.MAX_LABEL)
        self.group.textEdited.connect(self._group_typed)
        row.addWidget(self.group, stretch=1)
        if self._groups:
            pick = QPushButton("Groups ▾")
            pick.setStyleSheet(BUTTON_STYLE + " QPushButton::menu-indicator { image: none; }")
            pick.setMinimumSize(90, _ROW)
            pick.setAutoDefault(False)
            menu = QMenu(pick)
            menu.setStyleSheet(MENU_STYLE + "QMenu::item { padding: 9px 22px; }")
            for name in ["", *self._groups]:
                menu.addAction(name or "No group").triggered.connect(lambda _c=False, n=name: self.set_group(n))
            pick.setMenu(menu)
            row.addWidget(pick)
        self._add_row(grid, "Group", row)

        # The colours; in a group, the whole group's.
        row = QHBoxLayout()
        row.setSpacing(6)
        self.colors = QButtonGroup(self)
        for index, (name, color) in enumerate([("Theme colour", ACCENT), *USER_DATA_COLORS], start=-1):
            button = QPushButton()
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedSize(_ROW, _ROW)
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setStyleSheet(
                f"QPushButton {{ background-color: {QColor(color).name()}; border: 1px solid {BORDER};"
                f" border-radius: 6px; }} QPushButton:checked {{ border: 3px solid {TEXT_STRONG}; }}")
            # Ids from 0: QButtonGroup keeps -1 for itself.
            self.colors.addButton(button, index + 1)
            row.addWidget(button)
        row.addStretch(1)
        self._add_row(grid, "Colour", row)
        self._show_color(control.get("color"))

        self.fields = {}
        for key in _KEYS.get(control["kind"], ()):
            self.fields[key] = self._field(value_text(control[key]))
            self._add_row(grid, key.title(), self.fields[key])

        self._error = QLabel()
        self._error.setWordWrap(True)
        self._error.setStyleSheet(f"color: {STATUS_HIGH}; background: transparent;")
        layout.addWidget(self._error)
        if not interface_config.is_desktop():
            keyboard = OnScreenKeyboardWidget()
            keyboard.hideRequested.connect(keyboard.hide)
            layout.addWidget(keyboard)
        row = QHBoxLayout()
        row.addStretch(1)
        for text, role, slot in (("Cancel", "reject", self.reject), ("OK", "accept", self.confirm)):
            button = dialog_button(text, role)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            row.addWidget(button)
        layout.addLayout(row)

    def _field(self, text):
        field = QLineEdit(text)
        field.setMinimumHeight(_ROW)
        field.setStyleSheet(
            f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
            f" border-radius: 4px; padding: 4px 8px; font-size: 15px; }}"
            f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}")
        field.returnPressed.connect(self.confirm)
        return field

    @staticmethod
    def _add_row(grid, text, what):
        label = QLabel(text)
        label.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        row = grid.rowCount()
        grid.addWidget(label, row, 0)
        if isinstance(what, QWidget):
            grid.addWidget(what, row, 1)
        else:
            grid.addLayout(what, row, 1)

    def _show_color(self, index):
        self.colors.button(0 if index is None else index + 1).setChecked(True)

    def _group_typed(self, text):
        # A group already there: its colour.
        if text.strip() in self._groups:
            self._show_color(self._groups[text.strip()])

    def set_group(self, name):
        self.group.setText(name)
        self._group_typed(name)

    def confirm(self):
        new = {k: v for k, v in self._control.items() if k not in ("group", "color")}
        new["group"] = self.group.text()
        if self.colors.checkedId() > 0:
            new["color"] = self.colors.checkedId() - 1
        try:
            number = ud.input_port(self._doc, new["pin"]).type == "number"
            for key, field in self.fields.items():
                text = field.text().strip()
                if number:
                    try:
                        new[key] = float(text.replace(",", "."))
                    except ValueError:
                        raise ud.UserDataError(f"{key}: not a number.") from None
                else:
                    new[key] = text
            self.value = ud.check_control(self._doc, new)
        except ud.UserDataError as exc:
            self._error.setText(str(exc))
            return
        self.accept()


def ask_settings(parent, doc, controls, control):
    """The control as changed in its Settings window; None on Cancel."""
    dialog = SettingsDialog(parent, doc, controls, control)
    return dialog.value if dialog.exec() == SettingsDialog.Accepted else None


class ControlMenu:
    """The actions of a control's ⋮ menu. `read()` gives (doc, controls)
    as they are now; `apply(change)` saves `change(doc, controls)` -> the
    new controls or None (one Undo step). `show(pin)`: go to its control in
    the User Data tab (the Nodes view's menu has it; the tab's doesn't)."""

    def __init__(self, parent, read, apply, show=None):
        self._parent, self._read, self._apply, self._show = parent, read, apply, show

    def _find(self, pin, kind):
        doc, controls = self._read()
        return doc, controls, next((c for c in controls if (c["pin"], c["kind"]) == (pin, kind)), None)

    def entries(self, pin, kind):
        """[(text, slot)]."""
        show = [("☰   Show in User Data", lambda: self._show(pin))] if self._show is not None else []
        return [*show, ("⌨   Set value…", lambda: self.set_value(pin)),
                ("✎   Rename…", lambda: self.rename(pin, kind)),
                ("⚙   Settings…", lambda: self.settings(pin, kind)),
                ("✕   Remove from User Data", lambda: self.remove(pin, kind))]

    def popup(self, corner, pin, kind):
        """The menu, its right edge at `corner` (on the screen)."""
        # The panel's child, not the card's: a change makes the cards again.
        menu = QMenu(self._parent)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.setStyleSheet(MENU_STYLE + "QMenu::item { padding: 9px 22px; }")     # rows a finger can tap
        for text, slot in self.entries(pin, kind):
            menu.addAction(text).triggered.connect(lambda _checked=False, run=slot: run())
        corner.setX(corner.x() - menu.sizeHint().width())
        menu.popup(corner)
        return menu

    def set_value(self, pin):
        """Type the value (checked by the input, and those it is wired to)."""
        from cnc_ui.widgets.message_dialog import ask_text  # noqa: PLC0415

        doc, controls = self._read()
        control = next((c for c in controls if c["pin"] == pin), None)
        if doc is None or control is None:
            return
        port = ud.input_port(doc, pin)
        value = ask_text(self._parent, control["label"], "Value", value_text(ud.current_value(doc, pin)),
                         validator=lambda text: dn.check_value(port, text))      # NodeError is a ValueError
        if value is not None:
            self._apply(lambda doc, _controls: ud.set_value(doc, pin, value))

    def _replace(self, pin, kind, new):
        self._apply(lambda doc, controls: ud.replace_control(doc, controls, pin, kind, new))

    def rename(self, pin, kind):
        from .node_view import ask_name  # noqa: PLC0415

        _doc, _controls, control = self._find(pin, kind)
        name = ask_name(self._parent, control["label"]) if control is not None else None
        if name is not None and name != control["label"]:
            self._replace(pin, kind, dict(control, label=name))

    def settings(self, pin, kind):
        doc, controls, control = self._find(pin, kind)
        new = ask_settings(self._parent, doc, controls, control) if control is not None else None
        if new is not None and new != control:
            self._replace(pin, kind, new)

    def remove(self, pin, kind):
        self._replace(pin, kind, None)

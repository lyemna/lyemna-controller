# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings dialog > Interface: the screen layout (landscape, portrait
kiosk or desktop), the app-wide scrollbar width, the on-screen keyboard (always
shown, when typing, or off), the 3D views' mouse buttons and the HAL
editor switch (hal_access.py). The preview follows
the pending value; the whole app changes on the dialog's Save
(cnc_ui/interface_config.py)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import display_rotation, interface_config
from ..theme import (
    BORDER,
    BUTTON_STYLE,
    DEFAULT_SCROLLBAR_WIDTH,
    DISABLED_TEXT,
    START_LINE_ORANGE,
    TEXT_COLOR,
    TOGGLE_STYLE,
    scrollbar_style,
)

_STEP = 2
_STEP_BUTTON_STYLE = BUTTON_STYLE + " QPushButton { font-size: 18px; font-weight: 700; }"


_MOUSE_LABELS = {
    preset: "\n".join(
        f"{button.capitalize()}: {buttons[button].capitalize()}"
        for button in ("middle", "left", "right")
    )
    for preset, buttons in interface_config.MOUSE_PRESETS.items()
}


class InterfaceSettingsPage(QWidget):
    # Saved a new mouse preset (its key): the 3D views take it at once.
    mouseButtonsChanged = Signal(str)
    # Saved a new on-screen keyboard mode (its key, interface_config.KEYBOARD_MODES).
    keyboardModeChanged = Signal(str)
    # Saved a new screen layout (its key): the main window rebuilds in it.
    layoutChanged = Signal(str)
    # Saved a new portrait turn (its key) with the same layout: the main
    # window turns the screen (no rebuild needed).
    portraitTurnChanged = Signal(str)
    # Saved the HAL editor switch (on or off): the main window rebuilds
    # with or without the HAL section.
    halEditorChanged = Signal(bool)
    # Saved a new "page buttons at start" (its key): applied now too.
    sidebarAtStartChanged = Signal(str)
    # Saved a new UI zoom (percent): the window says it applies at the
    # next start (and offers Restart now where it can).
    zoomChanged = Signal(int)
    # Saved the Developer mode switch: the HAL section shows or hides
    # its Examples button at once (no rebuild).
    developerModeChanged = Signal(bool)

    _KEYBOARD_HINT = (
        "Always shown: under the pages (its own button hides it). When typing: "
        "hidden, it comes up when you tap a field to write in and goes when you "
        "leave it. Off: a real keyboard is plugged in, the on-screen one is "
        "removed. Applied at Save."
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self._width = interface_config.load_scrollbar_width()
        self._mouse = interface_config.load_mouse_preset()
        self._keyboard = interface_config.load_keyboard_mode()
        self._layout = interface_config.load_layout()
        self._turn = interface_config.load_portrait_turn()
        self._hal_editor = interface_config.load_hal_editor()
        self._sidebar = interface_config.load_sidebar_at_start()
        self._zoom = interface_config.load_zoom()
        self._developer = interface_config.load_developer_mode()
        # Until the main window says the machine's ini allows it
        # (set_hal_editor_allowed): the switch is offered off.
        self._hal_allowed = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("Interface")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)

        layout_name = QLabel("Screen layout")
        layout_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(layout_name)
        layout_hint = QLabel(
            "Landscape: the page buttons on the left, the 3D view and the pages "
            "side by side, for a wide screen. Portrait (kiosk): everything top to "
            "bottom (3D view, Spindle / Feed / Main, page buttons, page, keyboard), "
            "for a screen turned upright. Desktop (mouse): as Landscape, smaller "
            "and with icons, for a mouse and a real keyboard (no on-screen keyboard). "
            "Arranged at Save; Desktop's size and icons come at the next start."
        )
        layout_hint.setWordWrap(True)
        layout_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(layout_hint)
        layout_row = QHBoxLayout()
        layout_row.setSpacing(6)
        self._layout_group = QButtonGroup(self)
        self._layout_group.setExclusive(True)
        self._layout_buttons = {}
        for key, label in interface_config.LAYOUTS.items():
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 14px; }")
            btn.setMinimumSize(150, 40)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_layout(k))
            self._layout_group.addButton(btn)
            self._layout_buttons[key] = btn
            layout_row.addWidget(btn)
        layout_row.addStretch(1)
        root.addLayout(layout_row)

        turn_name = QLabel("Portrait: turn the screen")
        turn_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(turn_name)
        turn_hint = QLabel(
            "Turns the screen itself (and its touch panel) for Portrait (kiosk), and "
            "back for Landscape and Desktop. Pick the way the screen is mounted. After a turn you "
            f"have {display_rotation.KEEP_SECONDS} s to tap Keep, or it turns back. "
            "Don't turn: set the screen in the system's display settings."
        )
        turn_hint.setWordWrap(True)
        turn_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(turn_hint)
        turn_row = QHBoxLayout()
        turn_row.setSpacing(6)
        self._turn_group = QButtonGroup(self)
        self._turn_group.setExclusive(True)
        self._turn_buttons = {}
        for key, label in display_rotation.PORTRAIT_TURNS.items():
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 14px; }")
            btn.setMinimumSize(120, 40)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_turn(k))
            self._turn_group.addButton(btn)
            self._turn_buttons[key] = btn
            turn_row.addWidget(btn)
        turn_row.addStretch(1)
        root.addLayout(turn_row)
        root.addSpacing(10)

        # UI zoom: the same as Ctrl + / Ctrl - (a touch screen has no Ctrl
        # key). Applied at the next start, as Qt reads its scale then.
        zoom_grid = QGridLayout()
        zoom_grid.setContentsMargins(2, 0, 2, 6)
        zoom_grid.setHorizontalSpacing(12)
        zoom_grid.setVerticalSpacing(2)
        zoom_name = QLabel("Zoom")
        zoom_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        zoom_grid.addWidget(zoom_name, 0, 0)
        zoom_hint = QLabel(
            "Everything larger or smaller, in every layout (Ctrl + and Ctrl - on a "
            f"keyboard, Ctrl 0 for 100 %). {interface_config.ZOOM_MIN} - "
            f"{interface_config.ZOOM_MAX} %. Applied at the next start."
        )
        zoom_hint.setWordWrap(True)
        zoom_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        zoom_grid.addWidget(zoom_hint, 1, 0)
        zoom_stepper = QHBoxLayout()
        zoom_stepper.setSpacing(4)
        self._zoom_less_btn = QPushButton("−")
        self._zoom_more_btn = QPushButton("+")
        for btn, step in ((self._zoom_less_btn, -1), (self._zoom_more_btn, 1)):
            btn.setStyleSheet(_STEP_BUTTON_STYLE)
            btn.setFixedSize(40, 34)
            btn.clicked.connect(
                lambda _checked=False, s=step: self._set_zoom(self._zoom + s * interface_config.ZOOM_STEP)
            )
        self._zoom_value = QLabel()
        self._zoom_value.setAlignment(Qt.AlignCenter)
        self._zoom_value.setFixedWidth(64)
        zoom_stepper.addWidget(self._zoom_less_btn)
        zoom_stepper.addWidget(self._zoom_value)
        zoom_stepper.addWidget(self._zoom_more_btn)
        zoom_grid.addLayout(zoom_stepper, 0, 1, 2, 1, Qt.AlignTop)
        zoom_grid.setColumnStretch(0, 1)
        root.addLayout(zoom_grid)

        grid = QGridLayout()
        grid.setContentsMargins(2, 6, 2, 2)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(2)
        name = QLabel("Scrollbar width")
        name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        grid.addWidget(name, 0, 0)
        hint = QLabel(
            "Wider is easier to drag with a finger. "
            f"({interface_config.SCROLLBAR_WIDTH_MIN} - "
            f"{interface_config.SCROLLBAR_WIDTH_MAX} px, every scrollbar in the app)"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        grid.addWidget(hint, 1, 0)

        stepper = QHBoxLayout()
        stepper.setSpacing(4)
        self._less_btn = QPushButton("−")
        self._more_btn = QPushButton("+")
        for btn, step in ((self._less_btn, -_STEP), (self._more_btn, _STEP)):
            btn.setStyleSheet(_STEP_BUTTON_STYLE)
            btn.setFixedSize(40, 34)
            btn.clicked.connect(lambda _checked=False, s=step: self._set_width(self._width + s))
        self._value = QLabel()
        self._value.setAlignment(Qt.AlignCenter)
        self._value.setFixedWidth(64)
        stepper.addWidget(self._less_btn)
        stepper.addWidget(self._value)
        stepper.addWidget(self._more_btn)
        grid.addLayout(stepper, 0, 1, 2, 1, Qt.AlignTop)
        grid.setColumnStretch(0, 1)
        root.addLayout(grid)

        preview_label = QLabel("Preview")
        preview_label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(preview_label)
        self._preview = QScrollArea()
        # Short, so the page fits a small Settings panel (a 40 px bar still
        # leaves three lines).
        self._preview.setFixedHeight(120)
        self._preview.setWidgetResizable(False)
        sample = QLabel("\n".join(f"Line {i}" for i in range(1, 41)))
        sample.setStyleSheet(f"color: {TEXT_COLOR}; padding: 6px;")
        sample.setFixedWidth(1400)  # wider than the page: shows both bars
        sample.adjustSize()
        self._preview.setWidget(sample)
        root.addWidget(self._preview)

        root.addSpacing(10)
        keyboard_name = QLabel("On-screen keyboard")
        keyboard_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(keyboard_name)
        keyboard_hint = QLabel(self._KEYBOARD_HINT)
        self._keyboard_hint = keyboard_hint
        keyboard_hint.setWordWrap(True)
        keyboard_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(keyboard_hint)
        keyboard_row = QHBoxLayout()
        keyboard_row.setSpacing(6)
        self._keyboard_group = QButtonGroup(self)
        self._keyboard_group.setExclusive(True)
        self._keyboard_buttons = {}
        for key, label in interface_config.KEYBOARD_MODES.items():
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 14px; }")
            btn.setMinimumSize(150, 40)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_keyboard(k))
            self._keyboard_group.addButton(btn)
            self._keyboard_buttons[key] = btn
            keyboard_row.addWidget(btn)
        keyboard_row.addStretch(1)
        root.addLayout(keyboard_row)

        root.addSpacing(10)
        mouse_name = QLabel("3D view mouse buttons")
        mouse_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(mouse_name)
        mouse_hint = QLabel(
            "What each mouse button drags in the 3D views (machine and ncCam). "
            "The wheel always zooms; on the touchscreen, the Orbit / Pan / Zoom "
            "buttons still choose what a drag does."
        )
        mouse_hint.setWordWrap(True)
        mouse_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(mouse_hint)
        mouse_row = QHBoxLayout()
        mouse_row.setSpacing(6)
        self._mouse_group = QButtonGroup(self)
        self._mouse_group.setExclusive(True)
        self._mouse_buttons = {}
        for preset in interface_config.MOUSE_PRESETS:
            btn = QPushButton(_MOUSE_LABELS[preset])
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 10px; text-align: left; }")
            btn.setMinimumSize(150, 64)
            btn.clicked.connect(lambda _checked=False, p=preset: self._set_mouse(p))
            self._mouse_group.addButton(btn)
            self._mouse_buttons[preset] = btn
            mouse_row.addWidget(btn)
        mouse_row.addStretch(1)
        root.addLayout(mouse_row)

        root.addSpacing(10)
        sidebar_name = QLabel("Page buttons at start")
        sidebar_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(sidebar_name)
        sidebar_hint = QLabel(
            "The page buttons (Machine, Program, ...) when the controller starts. "
            "The menu button left of the logo shows or hides them at any time, and "
            "F1 to F12 open the pages in their order. Applied at Save."
        )
        sidebar_hint.setWordWrap(True)
        sidebar_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(sidebar_hint)
        sidebar_row = QHBoxLayout()
        sidebar_row.setSpacing(6)
        self._sidebar_group = QButtonGroup(self)
        self._sidebar_group.setExclusive(True)
        self._sidebar_buttons = {}
        for key, label in interface_config.SIDEBAR_AT_START.items():
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 14px; }")
            btn.setMinimumSize(120, 40)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_sidebar(k))
            self._sidebar_group.addButton(btn)
            self._sidebar_buttons[key] = btn
            sidebar_row.addWidget(btn)
        sidebar_row.addStretch(1)
        root.addLayout(sidebar_row)

        root.addSpacing(10)
        hal_name = QLabel("HAL editor (advanced)")
        hal_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(hal_name)
        self._hal_hint = QLabel("")
        self._hal_hint.setWordWrap(True)
        self._hal_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(self._hal_hint)
        hal_row = QHBoxLayout()
        hal_row.setSpacing(6)
        self._hal_group = QButtonGroup(self)
        self._hal_group.setExclusive(True)
        self._hal_buttons = {}
        for on, label in ((False, "Off"), (True, "On")):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 14px; }")
            btn.setMinimumSize(120, 40)
            btn.clicked.connect(lambda _checked=False, v=on: self._set_hal_editor(v))
            self._hal_group.addButton(btn)
            self._hal_buttons[on] = btn
            hal_row.addWidget(btn)
        hal_row.addStretch(1)
        root.addLayout(hal_row)

        root.addSpacing(10)
        dev_name = QLabel("Developer mode")
        dev_name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(dev_name)
        dev_hint = QLabel(
            "Tools for trying the controller. HAL section › Examples: open a HAL "
            "example as nodes, or load it into the running HAL (it stays until "
            "LinuxCNC stops). Needs the HAL editor. Applied at Save."
        )
        dev_hint.setWordWrap(True)
        dev_hint.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(dev_hint)
        dev_row = QHBoxLayout()
        dev_row.setSpacing(6)
        self._dev_group = QButtonGroup(self)
        self._dev_group.setExclusive(True)
        self._dev_buttons = {}
        for on, label in ((False, "Off"), (True, "On")):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 6px 14px; }")
            btn.setMinimumSize(120, 40)
            btn.clicked.connect(lambda _checked=False, v=on: self._set_developer(v))
            self._dev_group.addButton(btn)
            self._dev_buttons[on] = btn
            dev_row.addWidget(btn)
        dev_row.addStretch(1)
        root.addLayout(dev_row)

        self._message = QLabel("")
        root.addWidget(self._message)
        root.addStretch(1)

        # Reset to Default: under Settings' list of pages (settings_dialog).
        self._refresh()

    def _set_width(self, width):
        self._width = interface_config.clamp_scrollbar_width(width)
        self._refresh()

    def _set_keyboard(self, key):
        self._keyboard = key
        self._refresh()

    def _set_mouse(self, preset):
        self._mouse = preset
        self._refresh()

    def _set_zoom(self, percent):
        self._zoom = interface_config.clamp_zoom(percent)
        self._refresh()

    def _set_layout(self, key):
        self._layout = key
        self._refresh()

    def _set_turn(self, key):
        self._turn = key
        self._refresh()

    def _set_sidebar(self, key):
        self._sidebar = key
        self._refresh()

    def _set_hal_editor(self, on):
        self._hal_editor = bool(on) and self._hal_allowed
        self._refresh()

    def _set_developer(self, on):
        self._developer = bool(on)
        self._refresh()

    def set_hal_editor_allowed(self, allowed):
        """Whether the machine's ini ([DISPLAY] HAL_EDITOR) lets the
        operator turn the HAL editor on; when it doesn't, the switch is
        shown off and can't be changed."""
        self._hal_allowed = bool(allowed)
        if not self._hal_allowed:
            self._hal_editor = False
        self._refresh()

    def _reset_defaults(self):
        self._turn = display_rotation.DEFAULT_PORTRAIT_TURN
        self._mouse = interface_config.DEFAULT_MOUSE_PRESET
        self._keyboard = interface_config.DEFAULT_KEYBOARD_MODE
        self._layout = interface_config.DEFAULT_LAYOUT
        self._hal_editor = False
        self._developer = False
        self._sidebar = interface_config.DEFAULT_SIDEBAR_AT_START
        self._zoom = interface_config.DEFAULT_ZOOM
        self._set_width(DEFAULT_SCROLLBAR_WIDTH)

    def _refresh(self):
        saved = interface_config.load_scrollbar_width()
        self._mouse_buttons[self._mouse].setChecked(True)
        self._layout_buttons[self._layout].setChecked(True)
        self._turn_buttons[self._turn].setChecked(True)
        mouse_edited = self._mouse != interface_config.load_mouse_preset()
        self._keyboard_buttons[self._keyboard].setChecked(True)
        # Desktop has no on-screen keyboard: the choice is kept for the
        # touch layouts, but can't be made here while Desktop is picked.
        desktop = self._layout == "desktop"
        for btn in self._keyboard_buttons.values():
            btn.setEnabled(not desktop)
        self._keyboard_hint.setText(
            "Not used in Desktop (mouse): it has a real keyboard. The choice below "
            "is kept for Landscape and Portrait." if desktop else self._KEYBOARD_HINT
        )
        keyboard_edited = self._keyboard != interface_config.load_keyboard_mode()
        layout_edited = (self._layout != interface_config.load_layout()
                         or self._turn != interface_config.load_portrait_turn())
        self._sidebar_buttons[self._sidebar].setChecked(True)
        sidebar_edited = self._sidebar != interface_config.load_sidebar_at_start()
        self._hal_buttons[self._hal_editor].setChecked(True)
        for btn in self._hal_buttons.values():
            btn.setEnabled(self._hal_allowed)
        self._hal_hint.setText(
            "Adds the HAL section: the machine's HAL files as nodes and wires, live "
            "values, and editing (saved with a .bak). For setting up a machine; a "
            "wrong HAL file can stop it from starting. Applied at Save."
            if self._hal_allowed else
            "Not available on this machine: its ini file doesn't allow it "
            "([DISPLAY] HAL_EDITOR = YES)."
        )
        hal_edited = self._hal_editor != self._saved_hal_editor()
        self._dev_buttons[self._developer].setChecked(True)
        dev_edited = self._developer != interface_config.load_developer_mode()
        zoom_edited = self._zoom != interface_config.load_zoom()
        edited = (self._width != saved or mouse_edited or keyboard_edited or layout_edited
                  or hal_edited or sidebar_edited or zoom_edited or dev_edited)
        self._zoom_value.setText(f"{self._zoom} %")
        self._zoom_value.setStyleSheet(
            f"color: {START_LINE_ORANGE if zoom_edited else TEXT_COLOR}; font-size: 14px; "
            f"font-weight: 600; border: 1px solid {BORDER}; border-radius: 4px; padding: 4px;"
        )
        self._zoom_less_btn.setEnabled(self._zoom > interface_config.ZOOM_MIN)
        self._zoom_more_btn.setEnabled(self._zoom < interface_config.ZOOM_MAX)
        self._value.setText(f"{self._width} px")
        self._value.setStyleSheet(
            f"color: {START_LINE_ORANGE if self._width != saved else TEXT_COLOR}; font-size: 14px; "
            f"font-weight: 600; border: 1px solid {BORDER}; border-radius: 4px; padding: 4px;"
        )
        self._less_btn.setEnabled(self._width > interface_config.SCROLLBAR_WIDTH_MIN)
        self._more_btn.setEnabled(self._width < interface_config.SCROLLBAR_WIDTH_MAX)
        self._preview.setStyleSheet(
            f"QScrollArea {{ border: 1px solid {BORDER}; }}" + scrollbar_style(self._width)
        )
        self._message.setText("Changed values are saved with Save." if edited else "")
        self._message.setStyleSheet(f"color: {START_LINE_ORANGE}; font-weight: 600;")

    def revert(self):
        """Drop the pending edits and show the saved values."""
        self._mouse = interface_config.load_mouse_preset()
        self._keyboard = interface_config.load_keyboard_mode()
        self._layout = interface_config.load_layout()
        self._turn = interface_config.load_portrait_turn()
        self._hal_editor = self._saved_hal_editor()
        self._developer = interface_config.load_developer_mode()
        self._sidebar = interface_config.load_sidebar_at_start()
        self._zoom = interface_config.load_zoom()
        self._set_width(interface_config.load_scrollbar_width())

    def save(self):
        # Only a new width: a new app stylesheet restyles every widget in
        # the app (seconds on the Pi), and Save runs for any Settings page.
        if self._width != interface_config.load_scrollbar_width():
            interface_config.save_scrollbar_width(self._width)
            interface_config.apply_to_app(self._width)
        if self._mouse != interface_config.load_mouse_preset():
            interface_config.save_mouse_preset(self._mouse)
            self.mouseButtonsChanged.emit(self._mouse)
        if self._keyboard != interface_config.load_keyboard_mode():
            interface_config.save_keyboard_mode(self._keyboard)
            self.keyboardModeChanged.emit(self._keyboard)
        if self._sidebar != interface_config.load_sidebar_at_start():
            interface_config.save_sidebar_at_start(self._sidebar)
            self.sidebarAtStartChanged.emit(self._sidebar)
        if self._zoom != interface_config.load_zoom():
            interface_config.save_zoom(self._zoom)
            self.zoomChanged.emit(self._zoom)
        if self._developer != interface_config.load_developer_mode():
            interface_config.save_developer_mode(self._developer)
            self.developerModeChanged.emit(self._developer)
        # Last: the main window rebuilds the UI for these (after the dialog
        # has closed), which deletes this page.
        hal_changed = self._hal_editor != self._saved_hal_editor()
        if hal_changed:
            interface_config.save_hal_editor(self._hal_editor)
        layout_changed = self._layout != interface_config.load_layout()
        if layout_changed:
            interface_config.save_layout(self._layout)
        turn_changed = self._turn != interface_config.load_portrait_turn()
        if turn_changed:
            interface_config.save_portrait_turn(self._turn)
        self._refresh()
        # A new layout turns the screen with its rebuild.
        if layout_changed:
            self.layoutChanged.emit(self._layout)
        elif turn_changed:
            self.portraitTurnChanged.emit(self._turn)
        if hal_changed:
            self.halEditorChanged.emit(self._hal_editor)

    def _saved_hal_editor(self):
        # What the window shows: the saved switch, only where the ini allows it.
        return self._hal_allowed and interface_config.load_hal_editor()

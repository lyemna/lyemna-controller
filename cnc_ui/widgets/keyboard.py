# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QFrame,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
)

from .. import keyboard_themes
from .icons import icon, tinted_icon

# (label, width in half-key units) per row, left to right - a standard
# QWERTY layout with a trailing arrow-key cluster on rows 4-5, matching a
# real keyboard's physical proportions (Tab=1.5 keys, Caps=2, Shift=2.5,
# a single much wider Space bar) rather than every key getting one
# equal-width cell. Widths are in half-key units (a plain letter key is
# 2) so fractional key widths like 1.5/2.5 are exact integers here, with
# placement done by pixel geometry (see _layout_keys) rather than
# QGridLayout - a span-N grid cell also swallows N-1 lots of inter-column
# spacing, which fights exact square/fractional sizing once spans mix
# whole and half keys in the same layout.
#
# The bottom row's last two keys aren't real keyboard keys: "Hide" closes
# this on-screen keyboard (see hideRequested) instead of opening a
# context menu, since there's no physical keyboard to bring back with -
# this widget is the only way to type, so it needs its own visible way
# to dismiss itself.
_ROWS = [
    [("Esc", 2), ("`", 2), ("1", 2), ("2", 2), ("3", 2), ("4", 2), ("5", 2),
     ("6", 2), ("7", 2), ("8", 2), ("9", 2), ("0", 2), ("-", 2), ("=", 2), ("Backspace", 3)],
    [("Tab", 3), ("Q", 2), ("W", 2), ("E", 2), ("R", 2), ("T", 2), ("Y", 2),
     ("U", 2), ("I", 2), ("O", 2), ("P", 2), ("[", 2), ("]", 2), ("\\", 2), ("Del", 2)],
    [("Caps", 4), ("A", 2), ("S", 2), ("D", 2), ("F", 2), ("G", 2), ("H", 2),
     ("J", 2), ("K", 2), ("L", 2), (";", 2), ("'", 2), ("Enter", 5)],
    [("Shift", 5), ("Z", 2), ("X", 2), ("C", 2), ("V", 2), ("B", 2), ("N", 2),
     ("M", 2), (",", 2), (".", 2), ("/", 2), ("Up", 2), ("Shift R", 4)],
    [("Ctrl", 2), ("Menu", 2), ("Alt", 2), ("Space", 13), ("Alt", 2), ("Ctrl", 2),
     ("Left", 2), ("Down", 2), ("Right", 2), ("Hide", 2)],
]

# Side length of one half-key unit - every row is one full key (2 of
# these) tall, and a width-N key is N of these wide, so the whole
# keyboard's proportions scale from this one number.
_HALF_KEY_SIZE = 25
_KEY_SIZE = _HALF_KEY_SIZE * 2
# Space between keys (_MARGIN is around them). _layout_keys takes the gap off
# after rounding each cell, so every gap is exactly _GAP.
_GAP = 2
_MARGIN = 3

# US-layout shifted character for every non-letter printable key.
_SHIFTED = dict(zip("`1234567890-=[]\\;',./", "~!@#$%^&*()_+{}|:\"<>?"))

_SPECIAL_KEYS = {
    "Esc": Qt.Key_Escape,
    "Tab": Qt.Key_Tab,
    "Backspace": Qt.Key_Backspace,
    "Del": Qt.Key_Delete,
    "Enter": Qt.Key_Return,
    "Up": Qt.Key_Up,
    "Down": Qt.Key_Down,
    "Left": Qt.Key_Left,
    "Right": Qt.Key_Right,
    "Menu": Qt.Key_Menu,
}
_SPECIAL_TEXT = {"Tab": "\t", "Enter": "\r", "Esc": "\x1b"}
_KEY_ICON_PX = 18
_KEY_ICONS = {
    "Up": "arrow_up.svg",
    "Down": "arrow_down.svg",
    "Left": "arrow_left.svg",
    "Right": "arrow_right.svg",
}
_AUTO_REPEAT_KEYS = {"Backspace", "Del", "Up", "Down", "Left", "Right", "Space"}

# Arrow keys jog the machine (instead of being sent as key events) when
# no text field has focus - see OnScreenKeyboardWidget._arrow_pressed.
_ARROW_KEYS = {"Up", "Down", "Left", "Right"}


def _key_style(theme, key):
    """A key's stylesheet in `theme` (keyboard_themes.KeyboardTheme)."""
    background, text, hover = theme.colors(theme.role(key))
    return (
        "QPushButton {"
        f"background-color: {background}; color: {text}; "
        f"border: 1px solid {theme.border}; border-radius: 4px; padding: 4px;"
        "}"
        f"QPushButton:hover {{ background-color: {hover}; }}"
        "QPushButton:checked {"
        f"background-color: {theme.checked}; color: {theme.checked_text};"
        "}"
    )


def keyboard_preview(theme, width):
    """A small picture of the keyboard in `theme`, `width` px wide - the
    real layout (_ROWS), scaled."""
    half_cols = max(sum(w for _, w in row) for row in _ROWS)
    margin = max(3, width // 60)
    gap = max(1, width // 220)
    half = (width - 2 * margin - (half_cols - 1) * gap / 2) / half_cols
    key_h = 2 * half
    height = round(2 * margin + len(_ROWS) * key_h + (len(_ROWS) - 1) * gap)
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(theme.body))
    painter.drawRoundedRect(QRectF(0, 0, width, height), margin, margin)
    pitch = half + gap / 2
    for r, row in enumerate(_ROWS):
        y = margin + r * (key_h + gap)
        units = 0
        for key, w in row:
            x = margin + units * pitch
            units += w
            painter.setBrush(QColor(theme.colors(theme.role(key))[0]))
            painter.drawRoundedRect(QRectF(x, y, units * pitch - gap - (x - margin), key_h), 2, 2)
    painter.end()
    return pixmap


def focus_is_text_input():
    """True when the focused widget is somewhere text is typed - arrows
    there move the text cursor rather than jog the machine."""
    focus = QApplication.focusWidget()
    if isinstance(focus, QComboBox):
        return focus.isEditable()
    return isinstance(focus, (QLineEdit, QPlainTextEdit, QAbstractSpinBox)) or (
        focus is not None and focus.inherits("QTextEdit")
    )

def wants_keyboard(widget):
    """True when `widget` is a field the user writes in: the on-screen
    keyboard's "When typing" mode comes up for it. Read-only text (the
    program viewer, logs) doesn't count."""
    if widget is None:
        return False
    if isinstance(widget, QComboBox):
        return widget.isEditable()
    if isinstance(widget, (QLineEdit, QPlainTextEdit, QAbstractSpinBox)) or widget.inherits("QTextEdit"):
        return not widget.isReadOnly()
    return False


# Each modifier label maps to the shared state it toggles, so left and
# right Shift/Ctrl/Alt behave as one key.
_MODIFIER_KEYS = {
    "Shift": "shift", "Shift R": "shift",
    "Ctrl": "ctrl",
    "Alt": "alt",
    "Caps": "caps",
}


class OnScreenKeyboardWidget(QFrame):
    """A fixed-layout on-screen keyboard: every key is positioned by
    exact pixel geometry (see _layout_keys), not QGridLayout, so
    fractional key widths (Tab=1.5, Caps=2, Shift=2.5 keys, ...) come out
    pixel-exact with uniform gaps on every side instead of fighting
    QGridLayout's per-column spacing model.
    """

    # Emitted when "Hide" is clicked - this widget has no way to hide
    # itself (whatever contains it decides what "hidden" means, e.g.
    # main_window.py toggling its container's visibility), so it only
    # asks rather than acting directly.
    hideRequested = Signal()
    # An arrow key pressed/released while no text field has focus: jog
    # instead of a key event (Qt key code, Ctrl toggled). Pressed fires
    # once per physical hold, released when the finger lifts.
    jogKeyPressed = Signal(int, bool)
    jogKeyReleased = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.NoFocus)
        self._key_buttons = []

        self._modifiers = {"shift": False, "ctrl": False, "alt": False, "caps": False}
        # Arrow keys currently held as a jog, and ones whose trailing
        # clicked() must not also send a key event.
        self._jogging_keys = set()
        self._suppress_click = set()
        self._modifier_buttons = {name: [] for name in self._modifiers}
        self._char_buttons = []

        self._buttons = []
        for row in _ROWS:
            row_buttons = []
            for key, _width in row:
                btn = self._build_key(key)
                row_buttons.append(btn)
            self._buttons.append(row_buttons)
        self._refresh_labels()
        self.set_theme(keyboard_themes.theme(keyboard_themes.load_theme_name()))

        total_half_cols = max(sum(w for _, w in row) for row in _ROWS)
        self._content_width = total_half_cols * _HALF_KEY_SIZE + (total_half_cols - 1) * _GAP // 2
        self._content_height = len(_ROWS) * _KEY_SIZE + (len(_ROWS) - 1) * _GAP
        self.setMinimumSize(
            self._content_width + 2 * _MARGIN, self._content_height + 2 * _MARGIN
        )

    def set_theme(self, theme):
        """Recolour the keyboard (keyboard_themes.KeyboardTheme)."""
        self.setStyleSheet(f"background-color: {theme.body}; border-radius: 4px;")
        for key, btn in self._key_buttons:
            btn.setStyleSheet(_key_style(theme, key))
            if key in _KEY_ICONS:
                # The arrow icons in the key's text colour, so they read on
                # light keys and dark keys alike.
                text = theme.colors(theme.role(key))[1]
                btn.setIcon(tinted_icon(_KEY_ICONS[key], text, _KEY_ICON_PX * 2))

    def _build_key(self, key):
        if key in _KEY_ICONS:
            btn = QPushButton(self)
            btn.setIcon(icon(_KEY_ICONS[key]))
            btn.setIconSize(QSize(_KEY_ICON_PX, _KEY_ICON_PX))
            btn.setToolTip(key)
        else:
            btn = QPushButton(key, self)
        # Keys must never take focus, or every click would steal it from
        # the text field the key event is meant for.
        btn.setFocusPolicy(Qt.NoFocus)

        # Colours come from set_theme.
        self._key_buttons.append((key, btn))

        if key == "Hide":
            btn.clicked.connect(self.hideRequested.emit)
        elif key in _MODIFIER_KEYS:
            name = _MODIFIER_KEYS[key]
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, n=name: self._toggle_modifier(n))
            self._modifier_buttons[name].append(btn)
        else:
            if key in _AUTO_REPEAT_KEYS:
                btn.setAutoRepeat(True)
                btn.setAutoRepeatDelay(400)
                btn.setAutoRepeatInterval(60)
            if key in _ARROW_KEYS:
                btn.pressed.connect(lambda k=key, b=btn: self._arrow_pressed(k, b))
                btn.released.connect(lambda k=key, b=btn: self._arrow_released(k, b))
                btn.clicked.connect(lambda _checked=False, k=key: self._arrow_clicked(k))
            else:
                btn.clicked.connect(lambda _checked=False, k=key: self._press(k))
            if len(key) == 1:
                self._char_buttons.append((key, btn))
        return btn

    # Arrow keys: jog the machine while held, unless a text field has focus
    # (then they type, i.e. move the cursor, with auto-repeat as before).
    # Auto-repeat makes Qt re-emit released/clicked/pressed while the key
    # is still down; those repeats are recognized and ignored for jogging
    # (isDown() is still True on a repeat's released).

    def _arrow_pressed(self, key, _btn):
        if key in self._jogging_keys or focus_is_text_input():
            return
        self._jogging_keys.add(key)
        self.jogKeyPressed.emit(_SPECIAL_KEYS[key], self._modifiers["ctrl"])
        self._release_one_shot_modifiers()

    def _arrow_released(self, key, btn):
        if btn.isDown() or key not in self._jogging_keys:
            return
        self._jogging_keys.discard(key)
        self._suppress_click.add(key)
        self.jogKeyReleased.emit(_SPECIAL_KEYS[key])

    def _arrow_clicked(self, key):
        if key in self._suppress_click:
            self._suppress_click.discard(key)
            return
        if key in self._jogging_keys:
            return
        self._press(key)

    def _toggle_modifier(self, name):
        self._modifiers[name] = not self._modifiers[name]
        self._sync_modifier_buttons()
        self._refresh_labels()

    def _sync_modifier_buttons(self):
        for name, buttons in self._modifier_buttons.items():
            for btn in buttons:
                btn.setChecked(self._modifiers[name])

    def _is_upper(self):
        return self._modifiers["shift"] != self._modifiers["caps"]

    def _char_for(self, key):
        if key.isalpha():
            return key.upper() if self._is_upper() else key.lower()
        if self._modifiers["shift"]:
            return _SHIFTED.get(key, key)
        return key

    def _refresh_labels(self):
        for key, btn in self._char_buttons:
            btn.setText("&&" if self._char_for(key) == "&" else self._char_for(key))

    def _qt_modifiers(self):
        mods = Qt.NoModifier
        if self._modifiers["shift"]:
            mods |= Qt.ShiftModifier
        if self._modifiers["ctrl"]:
            mods |= Qt.ControlModifier
        if self._modifiers["alt"]:
            mods |= Qt.AltModifier
        return mods

    def _press(self, key):
        target = QApplication.focusWidget()
        if target is None:
            return

        mods = self._qt_modifiers()
        if key in _SPECIAL_KEYS:
            code, text = _SPECIAL_KEYS[key], _SPECIAL_TEXT.get(key, "")
        elif key == "Space":
            code, text = Qt.Key_Space, " "
        else:
            text = self._char_for(key)
            # Qt key codes for printable ASCII equal the uppercase code point.
            code = ord(text.upper())

        # With Ctrl/Alt held, send no text so the target treats it as a
        # shortcut (Ctrl+A select all, Ctrl+C copy, ...) instead of
        # inserting the character.
        if self._modifiers["ctrl"] or self._modifiers["alt"]:
            text = ""

        QApplication.sendEvent(target, QKeyEvent(QEvent.KeyPress, code, mods, text))
        QApplication.sendEvent(target, QKeyEvent(QEvent.KeyRelease, code, mods, text))
        self._release_one_shot_modifiers()

    def _release_one_shot_modifiers(self):
        # Shift/Ctrl/Alt apply to the next key only, like a phone keyboard;
        # Caps stays on until pressed again.
        changed = False
        for name in ("shift", "ctrl", "alt"):
            if self._modifiers[name]:
                self._modifiers[name] = False
                changed = True
        if changed:
            self._sync_modifier_buttons()
            self._refresh_labels()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_keys()

    def _layout_keys(self):
        # The keys fill the size the widget is given (never smaller than
        # _HALF_KEY_SIZE per half key and _KEY_SIZE per row): the main
        # window makes it as tall as the bottom panel, so the two line up.
        #
        # Each key sits in a cell whose edges are computed from its
        # cumulative half-key offset (half_units * pitch, the pitch
        # including the gap) and rounded once, rather than accumulating a
        # running float across keys - summing per-key rounding let widths
        # drift a pixel a few keys in. The gap is taken off after
        # rounding, so every gap is exactly _GAP while the key widths
        # absorb the rounding.
        half_cols = max(sum(w for _, w in row) for row in _ROWS)
        half_pitch = max(
            _HALF_KEY_SIZE + _GAP / 2, (self.width() - 2 * _MARGIN + _GAP) / half_cols
        )
        # Anchored right when the keys can't grow to fill the width.
        x_offset = max(_MARGIN, self.width() - _MARGIN + _GAP - half_cols * half_pitch)
        rows = len(_ROWS)
        row_pitch = max(_KEY_SIZE + _GAP, (self.height() - 2 * _MARGIN + _GAP) / rows)
        for index, (row, row_buttons) in enumerate(zip(_ROWS, self._buttons)):
            top = round(_MARGIN + index * row_pitch)
            bottom = round(_MARGIN + (index + 1) * row_pitch) - _GAP
            half_units = 0
            for (_key, width), btn in zip(row, row_buttons):
                left = round(x_offset + half_units * half_pitch)
                half_units += width
                right = round(x_offset + half_units * half_pitch) - _GAP
                btn.setGeometry(left, top, right - left, bottom - top)

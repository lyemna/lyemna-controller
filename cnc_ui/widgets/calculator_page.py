# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Calculator page: a touch keypad, the calculation line and its result,
with a History tab (tap a line to reuse its result) and a Saved tab of
named values (Insert puts the selected name in the calculation). Maths, limits
and persistence are in cnc_ui/calculator.py. In a narrow pages column (the
keyboard Off and the slider pulled in), History / Saved go under the keys.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import calculator
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    PANEL_BG,
    APP_BG,
    START_LINE_ORANGE_HOVER,
    UI_ORANGE,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    TAB_STYLE,
    TEXT_COLOR,
    WIDE_BUTTON_PADDING,
    ACCENT_TEXT,
    BUTTON_PRESSED,
    ORANGE_PRESSED,
    START_LINE_TEXT,
    TEXT_STRONG,
)
from .message_dialog import ask_confirm, ask_text

# Keys as (label, text inserted, kind, column span); text None: a special
# key handled in _press. Laid out like a phone calculator, with the
# scientific keys in a block on its left (as in landscape).
_FUNC, _DIGIT, _OPERATOR = "func", "digit", "operator"
_MAIN_KEYS = (
    (("AC", None, _FUNC, 1), ("±", None, _FUNC, 1), ("%", "%", _FUNC, 1), ("÷", "÷", _OPERATOR, 1)),
    (("7", "7", _DIGIT, 1), ("8", "8", _DIGIT, 1), ("9", "9", _DIGIT, 1), ("×", "×", _OPERATOR, 1)),
    (("4", "4", _DIGIT, 1), ("5", "5", _DIGIT, 1), ("6", "6", _DIGIT, 1), ("−", "−", _OPERATOR, 1)),
    (("1", "1", _DIGIT, 1), ("2", "2", _DIGIT, 1), ("3", "3", _DIGIT, 1), ("+", "+", _OPERATOR, 1)),
    (("0", "0", _DIGIT, 2), (".", ".", _DIGIT, 1), ("=", None, _OPERATOR, 1)),
)
_SCIENCE_KEYS = (
    (("sin", "sin(", _FUNC, 1), ("cos", "cos(", _FUNC, 1), ("tan", "tan(", _FUNC, 1)),
    (("asin", "asin(", _FUNC, 1), ("acos", "acos(", _FUNC, 1), ("atan", "atan(", _FUNC, 1)),
    (("√", "√(", _FUNC, 1), ("xʸ", "^", _FUNC, 1), ("π", "π", _FUNC, 1)),
    (("(", "(", _FUNC, 1), (")", ")", _FUNC, 1), ("ans", "ans", _FUNC, 1)),
    (("e", "e", _FUNC, 1), ("⌫", None, _FUNC, 2)),
)
_KEY_HEIGHT = 54  # smallest key side
_LISTS_WIDTH = 280
# History / Saved under the keys (narrow column): this tall, so the keys
# keep most of the page.
_LISTS_HEIGHT_BELOW = 300
_LISTS_BG = BUTTON_BG  # History / Saved section
_ORANGE_PRESSED = ORANGE_PRESSED


def _key_style(kind, label):
    background, hover, pressed, color = {
        _FUNC: (BUTTON_BG, BUTTON_HOVER, BORDER, TEXT_COLOR),
        _DIGIT: (BUTTON_HOVER, BUTTON_PRESSED, BORDER, TEXT_STRONG),
        # The 3D view's rapid-move orange, with dark text like the MPG chip.
        _OPERATOR: (UI_ORANGE, START_LINE_ORANGE_HOVER, _ORANGE_PRESSED, START_LINE_TEXT),
    }[kind]
    size = 26 if kind == _OPERATOR else (16 if len(label) > 2 else 22)
    return (
        "QPushButton {"
        f"background-color: {background}; color: {color}; border: none; "
        f"border-radius: 6px; font-size: {size}px; font-weight: 600;"
        "}"
        f"QPushButton:hover {{ background-color: {hover}; }}"
        f"QPushButton:pressed {{ background-color: {pressed}; }}"
    )

_DISPLAY_STYLE = (
    "QLineEdit {"
    f"background-color: transparent; color: {TEXT_COLOR}; border: none; "
    f"border-bottom: 1px solid {BORDER}; padding: 4px 10px; font-size: 20px;"
    "}"
    f"QLineEdit:focus {{ border-bottom: 1px solid {ACCENT}; }}"
)
_LIST_STYLE = (
    "QListWidget {"
    f"background-color: {_LISTS_BG}; color: {TEXT_COLOR}; border: none; "
    "outline: none; font-size: 15px;"
    "}"
    f"QListWidget::item {{ padding: 8px; border-bottom: 1px solid {BORDER}; }}"
    f"QListWidget::item:selected {{ background-color: {ACCENT}; color: {ACCENT_TEXT}; }}"
)


class _SquareKeypad(QWidget):
    """Square keys in a grid, as big as the space allows (a wide key spans
    columns); the grid sits at the top, centered. `group_gap_after`: a
    wider gap after that many columns (scientific block | main keys)."""

    SPACING = 6
    GROUP_GAP = 14
    MAX_KEY = 96

    def __init__(self, columns, rows, group_gap_after=0, parent=None):
        super().__init__(parent)
        self._columns = columns
        self._rows = rows
        self._group_after = group_gap_after
        self._keys = []
        gaps = (columns - 1) * self.SPACING + (self.GROUP_GAP if group_gap_after else 0)
        self.setMinimumSize(columns * _KEY_HEIGHT + gaps, rows * _KEY_HEIGHT + (rows - 1) * self.SPACING)

    def add(self, button, row, col, span=1):
        button.setParent(self)
        self._keys.append((button, row, col, span))

    def _x(self, col, side):
        extra = self.GROUP_GAP - self.SPACING if self._group_after and col >= self._group_after else 0
        return col * (side + self.SPACING) + extra

    def resizeEvent(self, event):
        super().resizeEvent(event)
        gaps_x = (self._columns - 1) * self.SPACING + (
            self.GROUP_GAP - self.SPACING if self._group_after else 0
        )
        gaps_y = (self._rows - 1) * self.SPACING
        side = min(
            (self.width() - gaps_x) // self._columns,
            (self.height() - gaps_y) // self._rows,
            self.MAX_KEY,
        )
        side = max(1, side)
        left = (self.width() - (self._columns * side + gaps_x)) // 2
        for button, row, col, span in self._keys:
            width = span * side + (span - 1) * self.SPACING
            button.setGeometry(left + self._x(col, side), row * (side + self.SPACING), width, side)


class CalculatorPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._ans = 0.0
        self._history = calculator.load_history()
        self._saved = calculator.load_saved()

        self._root = QBoxLayout(QBoxLayout.LeftToRight, self)
        self._root.setContentsMargins(3, 3, 3, 3)
        self._root.setSpacing(8)
        self._root.addLayout(self._build_calculator(), stretch=1)
        self._lists = self._build_lists()
        self._root.addWidget(self._lists)
        self._side_by_side = None
        self._set_side_by_side(True)
        self._refresh_history()
        self._refresh_saved()

    # -- width ------------------------------------------------------------------

    def _side_by_side_width(self):
        """The narrowest page that still fits the keys and the lists side by
        side; narrower, the lists go under the keys."""
        margins = self._root.contentsMargins()
        return (self._keys.minimumWidth() + self._root.spacing() + _LISTS_WIDTH
                + margins.left() + margins.right())

    def _set_side_by_side(self, side_by_side):
        if side_by_side == self._side_by_side:
            return
        self._side_by_side = side_by_side
        if side_by_side:
            self._root.setDirection(QBoxLayout.LeftToRight)
            self._lists.setMinimumHeight(0)
            self._lists.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX
            self._lists.setFixedWidth(_LISTS_WIDTH)  # the rest goes to the (square) keys
        else:
            self._root.setDirection(QBoxLayout.TopToBottom)
            self._lists.setMinimumWidth(0)
            self._lists.setMaximumWidth(16777215)
            self._lists.setFixedHeight(_LISTS_HEIGHT_BELOW)

    def is_side_by_side(self):
        return self._side_by_side

    def resizeEvent(self, event):
        # The pages' scroll area gives the page exactly the column's width
        # (stackside.VerticalScrollArea), so this is the real room.
        self._set_side_by_side(event.size().width() >= self._side_by_side_width())
        super().resizeEvent(event)

    # -- building ------------------------------------------------------------

    def _build_calculator(self):
        layout = QVBoxLayout()
        layout.setSpacing(6)

        screen = QFrame()
        screen.setObjectName("calcScreen")
        screen.setStyleSheet(
            f"QFrame#calcScreen {{ background-color: {PANEL_BG}; border: 1px solid {BORDER}; "
            "border-radius: 6px; }"
        )
        screen_layout = QVBoxLayout(screen)
        screen_layout.setContentsMargins(4, 4, 4, 4)
        screen_layout.setSpacing(0)
        self._display = QLineEdit()
        self._display.setStyleSheet(_DISPLAY_STYLE)
        self._display.setAlignment(Qt.AlignRight)
        self._display.setMaxLength(calculator.MAX_EXPRESSION)
        self._display.setPlaceholderText("e.g. 25.4 × 3 + √(2)")
        self._display.returnPressed.connect(self._calculate)
        self._display.textEdited.connect(lambda _text: self._show_result(""))
        screen_layout.addWidget(self._display)

        self._result = QLabel()
        self._result.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._result.setMinimumHeight(64)
        screen_layout.addWidget(self._result)
        layout.addWidget(screen)
        self._show_result("")

        keypad = _SquareKeypad(columns=7, rows=5, group_gap_after=3)
        self._keypad(keypad, _SCIENCE_KEYS, 0)
        self._keypad(keypad, _MAIN_KEYS, 3)
        layout.addWidget(keypad, stretch=1)
        self._keys = keypad
        return layout

    def _keypad(self, keypad, rows, first_col):
        for row, keys in enumerate(rows):
            col = first_col
            for label, text, kind, span in keys:
                btn = QPushButton(label)
                btn.setStyleSheet(_key_style(kind, label))
                btn.setFocusPolicy(Qt.NoFocus)
                btn.clicked.connect(lambda _checked=False, k=label, t=text: self._press(k, t))
                keypad.add(btn, row, col, span)
                col += span

    def _build_lists(self):
        tabs = QTabWidget()
        tabs.setStyleSheet(
            TAB_STYLE
            + f" QTabWidget::pane {{ background-color: {_LISTS_BG}; "
            "border-bottom-left-radius: 6px; border-bottom-right-radius: 6px; }"
            " QTabWidget > QStackedWidget > QWidget { background-color: transparent; }"
        )

        history_tab = QWidget()
        history_layout = QVBoxLayout(history_tab)
        history_layout.setContentsMargins(6, 6, 6, 6)
        history_layout.setSpacing(6)
        self._history_list = QListWidget()
        self._history_list.setStyleSheet(_LIST_STYLE)
        self._history_list.itemClicked.connect(self._use_history)
        history_layout.addWidget(self._history_list, stretch=1)
        clear_btn = self._small_button(
            "Clear History", self._clear_history,
            BUTTON_STYLE + f" QPushButton {{ background-color: {BUTTON_HOVER}; }}"
            f" QPushButton:hover {{ background-color: {BUTTON_PRESSED}; }}",
        )
        history_layout.addWidget(clear_btn)
        tabs.addTab(history_tab, "History")

        saved_tab = QWidget()
        saved_layout = QVBoxLayout(saved_tab)
        saved_layout.setContentsMargins(6, 6, 6, 6)
        saved_layout.setSpacing(6)
        self._saved_list = QListWidget()
        self._saved_list.setStyleSheet(_LIST_STYLE)
        self._saved_list.itemSelectionChanged.connect(self._refresh_saved_buttons)
        self._saved_list.itemDoubleClicked.connect(lambda _item: self._use_saved())
        saved_layout.addWidget(self._saved_list, stretch=1)
        row = QHBoxLayout()
        row.setSpacing(6)
        self._save_btn = self._small_button("Save Result…", self._save_result)
        self._use_btn = self._small_button("Insert", self._use_saved)
        self._use_btn.setToolTip("Put the selected value's name in the calculation")
        self._delete_btn = self._small_button("Delete", self._delete_saved, STOP_BUTTON_STYLE)
        row.addWidget(self._save_btn)
        row.addWidget(self._use_btn)
        row.addWidget(self._delete_btn)
        saved_layout.addLayout(row)
        tabs.addTab(saved_tab, "Saved")
        return tabs

    def _small_button(self, text, slot, style=BUTTON_STYLE):
        btn = QPushButton(text)
        btn.setStyleSheet(
            style + WIDE_BUTTON_PADDING + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
        )
        btn.setMinimumHeight(40)
        btn.clicked.connect(slot)
        return btn

    # -- keypad --------------------------------------------------------------

    def _press(self, label, text):
        if label == "=":
            self._calculate()
        elif label == "AC":
            self._display.clear()
            self._show_result("")
        elif label == "±":
            self._negate()
        elif label == "⌫":
            self._display.backspace()
        else:
            self._insert(text)
        self._display.setFocus()

    def _negate(self):
        # The whole line: −(…) on, and back off again.
        text = self._display.text().strip()
        if not text:
            text = calculator.format_number(self._ans)
        if text.startswith("−(") and text.endswith(")"):
            text = text[2:-1]
        else:
            text = f"−({text})"
        if len(text) <= calculator.MAX_EXPRESSION:
            self._display.setText(text)
            self._show_result("")

    def _insert(self, text):
        self._display.insert(text)
        self._show_result("")

    def _calculate(self):
        expression = self._display.text().strip()
        if not expression:
            return
        try:
            value = calculator.evaluate(expression, self._ans, self._saved)
        except calculator.CalcError as exc:
            self._show_result(str(exc), error=True)
            return
        self._ans = value
        self._show_result(calculator.format_number(value))
        if not self._history or self._history[0] != (expression, value):
            self._history.insert(0, (expression, value))
            del self._history[calculator.MAX_HISTORY:]
            calculator.save_history(self._history)
            self._refresh_history()

    def _show_result(self, text, error=False):
        self._result_error = error
        self._result.setText(text or "0")
        color = STATUS_HIGH if error else (TEXT_STRONG if text else DISABLED_TEXT)
        size = 15 if error else 44
        self._result.setStyleSheet(
            f"color: {color}; font-size: {size}px; font-weight: 700; background: transparent;"
        )

    # -- history -------------------------------------------------------------

    def _refresh_history(self):
        self._history_list.clear()
        for expression, value in self._history:
            item = QListWidgetItem(f"{expression}\n= {calculator.format_number(value)}")
            item.setData(Qt.UserRole, value)
            self._history_list.addItem(item)

    def _use_history(self, item):
        self._insert(calculator.format_number(item.data(Qt.UserRole)))
        self._history_list.clearSelection()

    def _clear_history(self):
        if self._history and ask_confirm(
            self, "Clear History", "Delete all calculations in the history?",
            confirm="Clear", cancel="Cancel", destructive=True,
        ):
            self._history = []
            calculator.save_history(self._history)
            self._refresh_history()

    # -- saved values --------------------------------------------------------

    def _refresh_saved(self):
        self._saved_list.clear()
        for name, value in self._saved.items():
            item = QListWidgetItem(f"{name} = {calculator.format_number(value)}")
            item.setData(Qt.UserRole, name)
            self._saved_list.addItem(item)
        self._refresh_saved_buttons()

    def _refresh_saved_buttons(self):
        selected = self._saved_list.currentItem() is not None and bool(
            self._saved_list.selectedItems()
        )
        self._use_btn.setEnabled(selected)
        self._delete_btn.setEnabled(selected)

    def _use_saved(self):
        item = self._saved_list.currentItem()
        if item is not None:
            self._insert(item.data(Qt.UserRole))

    def _save_result(self):
        # Calculates first, so what's saved is what the line says now.
        if self._display.text().strip():
            self._calculate()
            if self._result_error:
                return
        value = self._ans
        name = ask_text(
            self, "Save Value",
            f"Name for {calculator.format_number(value)} (use it in calculations):",
            "", "Save", lambda text: calculator.validate_name(text, self._saved),
        )
        if name is None:
            return
        if name in self._saved and not ask_confirm(
            self, "Save Value",
            f"Replace {name} = {calculator.format_number(self._saved[name])}?",
            confirm="Replace", cancel="Cancel",
        ):
            return
        self._saved[name] = value
        calculator.save_saved(self._saved)
        self._refresh_saved()

    def _delete_saved(self):
        item = self._saved_list.currentItem()
        if item is None:
            return
        name = item.data(Qt.UserRole)
        if ask_confirm(self, "Delete Value", f"Delete {name}?",
                       confirm="Delete", cancel="Cancel", destructive=True):
            self._saved.pop(name, None)
            calculator.save_saved(self._saved)
            self._refresh_saved()

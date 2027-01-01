# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The User Data tab (beside the Browser, right column in 3D): the controls
of a node-made part's User Data (user_data.py), each a card in its colour
with its name, the control itself, and ⋮: its menu (user_data_menu.py:
value, name, group, colour and range, remove). The controls of a group
are together under its name:

- Slider: the value on release (a drag would rebuild the part at every
  step and make an Undo step each), or a moment after a key; its value beside it, a double tap on it types one.
- Number field: the value on Enter.
- − / + buttons: one step down / up (a double tap on the value types one).
- Checkbox: its off / on values.
- Choice list: an option input's choices.

Each change is one graph edit (node_view.edit_graph: compiled, saved,
one Undo step), the same as typing the value on the node; the Nodes view
follows. An input with a wire into it takes the wire's value: its control
is greyed out ("wired").
"""

import shiboken6

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from cnc_ui.theme import (
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_STYLE,
    CHECKBOX_STYLE,
    COMBO_STYLE,
    PANEL_BG,
    STATUS_HIGH,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
)

from . import design_nodes as dn
from . import user_data as ud
from .user_data_menu import ControlMenu, color_of
from .user_data_menu import value_text as _text

_ROW = 36                 # px: a finger's row
_NAME_W = 112             # px: a control's name, left of it
_TOOL_W = 30              # px: its ⋮ button (a row tall)
_KNOB = 14                # px: a slider's circle, its border included
_GRAB = 20                # px each side of the circle that take it (a finger)
_MAX_SLIDER_STEPS = 10000
_SETTLE_MS = 350          # a key: the value once the slider settles
_FIELD = (
    f"QLineEdit {{ background-color: {BUTTON_BG}; color: {TEXT_STRONG}; border: 1px solid {BORDER};"
    " border-radius: 4px; padding: 2px 6px; font-size: 13px; }"
)


def _card_style(color, focused=False):
    """A card with its value's colour along its left edge."""
    border = f"2px solid {ACCENT}" if focused else f"1px solid {BORDER}"
    return (f"QFrame#userDataCard {{ background-color: {PANEL_BG}; border: {border};"
            f" border-left: 3px solid {color}; border-radius: 6px; }}")


_SLIDER = (
    f"QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border: none; border-radius: 2px; }}"
    f"QSlider::sub-page:horizontal {{ background: @color; border-radius: 2px; }}"
    f"QSlider::handle:horizontal {{ background: {TEXT_STRONG}; border: 1px solid {BORDER};"
    f" width: {_KNOB - 2}px; margin: -5px 0; border-radius: {_KNOB // 2}px; }}"
    f"QSlider::handle:horizontal:disabled {{ background: {TEXT_MUTED}; }}"
)
_EMPTY = ("No User Data yet. In the Nodes view, right-click an input (a width, a distance, an "
          "operation…) or drag a wire from it onto empty space, then Add to User Data: a slider, "
          "a number field, − / + buttons, a checkbox or a choice list shows here, with the name "
          "you give it. A number gets its own card on the graph: wire it into every input that "
          "takes it.")
_NO_GRAPH = "User Data works on a part made with nodes (Nodes, top right)."


class _ValueLabel(QLabel):
    """A control's value; a double tap types a new one (on_edit())."""

    def __init__(self, text, on_edit):
        super().__init__(text)
        self._on_edit = on_edit
        self.setToolTip("Double tap to type a value")

    def mouseDoubleClickEvent(self, event):
        self._on_edit()
        event.accept()


class _Slider(QSlider):
    """A thin slider with a small circle, still easy for a finger: a press
    near the circle takes it, one elsewhere on the line brings it there
    (Qt's own needs the circle itself, else it jumps ten steps)."""

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self._offset = 0.0              # from the press to the circle's middle

    def _middle(self):
        span = max(1, self.width() - _KNOB)
        steps = max(1, self.maximum() - self.minimum())
        return _KNOB / 2 + span * (self.sliderPosition() - self.minimum()) / steps

    def _move_to(self, x):
        span = max(1, self.width() - _KNOB)
        part = min(1.0, max(0.0, (x - _KNOB / 2) / span))
        self.setSliderPosition(self.minimum() + round(part * (self.maximum() - self.minimum())))

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        event.accept()
        x = event.position().x()
        self.setSliderDown(True)
        self._offset = self._middle() - x
        if abs(self._offset) > _GRAB:
            self._offset = 0.0
            self._move_to(x)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._move_to(event.position().x() + self._offset)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isSliderDown():
            self.setSliderDown(False)   # sliderReleased
            event.accept()


def _button(text, tip, slot, width=_ROW):
    button = QPushButton(text)
    button.setFixedSize(width, _ROW)
    button.setStyleSheet(BUTTON_STYLE + " QPushButton { padding: 0px; }")
    button.setToolTip(tip)
    button.clicked.connect(slot)
    return button


class UserDataPanel(QWidget):
    """The User Data tab's content: the controls as cards, in a scroll area."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self._shown_key = None          # the controls the cards show (rebuilt when they change)
        self._updaters = {}             # (pin, kind): show(value) on its card
        self._card_of = {}              # pin: its first card (focus)
        self._doc = None
        self._controls = []
        self._menu = ControlMenu(self, lambda: (self._doc, self._controls), self._apply)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)
        self._message = QLabel()
        self._message.setWordWrap(True)
        self._say("")
        root.addWidget(self._message)
        scroll = self._scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._body = QWidget()
        self._body.setStyleSheet("background: transparent;")
        self._cards = QVBoxLayout(self._body)
        self._cards.setContentsMargins(0, 0, 0, 0)
        self._cards.setSpacing(4)
        scroll.setWidget(self._body)
        root.addWidget(scroll, stretch=1)
        plugin.context.design.designChanged.connect(self._on_design_changed)
        self.refresh()

    # -- reading the part ---------------------------------------------------------------

    def _read(self):
        """(doc, controls) of the current part, or (None, []) without a graph."""
        from .node_view import graph_entry, load_graph, load_user_data  # noqa: PLC0415

        model3d = list((self._plugin.context.design.current() or {}).get("model3d") or [])
        if graph_entry(model3d) is None:
            return None, []
        try:
            doc, _positions = load_graph(model3d)
        except dn.NodeError:
            return None, []
        return doc, load_user_data(model3d, doc)

    def _on_design_changed(self, _design):
        if shiboken6.isValid(self):
            self.refresh()

    def refresh(self):
        doc, controls = self._read()
        values = {}
        if doc is not None:
            for c in controls:
                values[c["pin"]] = (ud.current_value(doc, c["pin"]), ud.wired(doc, c["pin"]))
        # Rebuilt only when the controls (or what is wired) change: a value
        # set from a card (or Undo) updates the cards in place, so a slider
        # being used is never deleted under the finger.
        key = repr((doc is not None, controls, sorted((p, w) for p, (_v, w) in values.items())))
        self._doc, self._controls = doc, controls
        if key == self._shown_key:
            for (pin, _kind), show in self._updaters.items():
                if pin in values:
                    show(values[pin][0])
            return
        self._shown_key = key
        self._updaters = {}
        self._card_of = {}
        while self._cards.count():
            item = self._cards.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if doc is None or not controls:
            hint = QLabel(_NO_GRAPH if doc is None else _EMPTY)
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 13px; padding: 8px;")
            self._cards.addWidget(hint)
        else:
            # Those without a group first, then each group under its name.
            group = None
            order = [None, *ud.groups(controls)]
            for control in sorted(controls, key=lambda c: order.index(c.get("group"))):
                if control.get("group") != group:
                    group = control["group"]
                    title = QLabel(group)
                    title.setObjectName("userDataGroup")
                    title.setStyleSheet(f"color: {color_of(control)}; font-size: 13px; font-weight: 700;"
                                        " padding: 8px 2px 2px 2px;")
                    self._cards.addWidget(title)
                card = self._card(control)
                self._card_of.setdefault(control["pin"], card)
                self._cards.addWidget(card)
        self._cards.addStretch(1)

    def _say(self, text, error=False):
        self._message.setText(text)
        self._message.setVisible(bool(text))
        self._message.setStyleSheet(f"color: {STATUS_HIGH if error else ACCENT}; font-size: 13px;")

    # -- the cards ------------------------------------------------------------------------

    def _card(self, control):
        card = QFrame()
        card.setObjectName("userDataCard")
        card.setStyleSheet(_card_style(color_of(control)))
        card.setProperty("color", color_of(control))
        box = QVBoxLayout(card)
        box.setContentsMargins(8, 3, 4, 3)
        box.setSpacing(2)
        # One row a control (name, control, value, its buttons): ten of
        # them fit the column without scrolling.
        row = QHBoxLayout()
        row.setSpacing(6)
        name = QLabel(control["label"])
        name.setFixedWidth(_NAME_W)
        name.setStyleSheet(f"color: {TEXT_STRONG}; font-size: 13px; font-weight: 700; border: none;")
        name.setToolTip(f"{control['label']}: {control['pin']} · {ud.KIND_TITLES[control['kind']]}")
        row.addWidget(name)
        pin, kind = control["pin"], control["kind"]
        value = ud.current_value(self._doc, pin)
        wired = ud.wired(self._doc, pin)
        getattr(self, f"_{kind}")(row, control, value)
        more = _button("⋮", "Value, name, settings (group, colour, range), remove",
                       lambda: self._show_menu(more, pin, kind), _TOOL_W)
        more.setStyleSheet(more.styleSheet() + " QPushButton { font-size: 18px; font-weight: 700; }")
        more.setAccessibleName(f"{control['label']}: menu")
        row.addWidget(more)
        box.addLayout(row)
        if wired:
            note = QLabel("wired: its value comes from the graph")
            note.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; border: none;")
            box.addWidget(note)
            for widget in card.findChildren(QWidget):
                if isinstance(widget, (QSlider, QLineEdit, QCheckBox, QComboBox)) or \
                        (isinstance(widget, QPushButton) and widget.text() in ("−", "+")):
                    widget.setEnabled(False)
        return card

    def menu_actions(self, pin, kind):
        """[(text, slot)] of a control's ⋮ menu."""
        return self._menu.entries(pin, kind)

    def _show_menu(self, button, pin, kind):
        corner = button.mapToGlobal(button.rect().bottomRight())
        corner.setY(corner.y() + 2)
        self._menu.popup(corner, pin, kind)

    def _value_label(self, value, pin):
        label = _ValueLabel(_text(value), lambda: self._menu.set_value(pin))
        label.setMinimumWidth(40)
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        label.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 13px; border: none;")
        return label

    def _slider(self, row, control, value):
        low, step = control["min"], control["step"]
        steps = min(_MAX_SLIDER_STEPS, max(1, round((control["max"] - low) / step)))
        slider = _Slider()
        slider.setRange(0, steps)
        slider.setMinimumHeight(_ROW)
        slider.setStyleSheet(_SLIDER.replace("@color", color_of(control)))
        label = self._value_label(value, control["pin"])
        pin = control["pin"]

        def position_of(number):
            return round((min(control["max"], max(low, float(number))) - low) / step)

        def at(position):
            return ud.snap(control, low + position * step)

        settle = QTimer(slider)
        settle.setSingleShot(True)
        settle.setInterval(_SETTLE_MS)

        def moved(position):
            label.setText(_text(at(position)))
            if not slider.isSliderDown():
                settle.start()          # a key or the wheel

        def settled():
            if not slider.isSliderDown():   # still held: its release sets it
                self._set(pin, at(slider.value()))

        def released():
            settle.stop()
            self._set(pin, at(slider.value()))

        def show(number):
            slider.blockSignals(True)
            slider.setValue(position_of(number))
            slider.blockSignals(False)
            label.setText(_text(number))

        slider.setValue(position_of(value))
        slider.valueChanged.connect(moved)
        settle.timeout.connect(settled)
        slider.sliderReleased.connect(released)
        self._updaters[(pin, control["kind"])] = show
        row.addWidget(slider, stretch=1)
        row.addWidget(label)

    def _number(self, row, control, value):
        field = QLineEdit(_text(value))
        field.setMinimumHeight(_ROW)
        field.setStyleSheet(_FIELD)
        field.returnPressed.connect(lambda: self._set(control["pin"], field.text()))
        self._updaters[(control["pin"], control["kind"])] = lambda number: field.setText(_text(number))
        row.addWidget(field, stretch=1)

    def _stepper(self, row, control, value):
        pin = control["pin"]
        label = self._value_label(value, pin)

        def step(direction):
            number = float(ud.current_value(self._doc, pin))
            self._set(pin, ud.snap(control, number + direction * control["step"]))
        row.addWidget(_button("−", f"One step down ({_text(control['step'])})", lambda: step(-1)))
        row.addWidget(label, stretch=1)
        row.addWidget(_button("+", f"One step up ({_text(control['step'])})", lambda: step(1)))
        self._updaters[(pin, control["kind"])] = lambda number: label.setText(_text(number))

    def _checkbox(self, row, control, value):
        box = QCheckBox(f"{_text(control['off'])} → {_text(control['on'])}")
        box.setStyleSheet(CHECKBOX_STYLE)
        box.setMinimumHeight(_ROW)
        box.setChecked(value == control["on"])
        box.toggled.connect(lambda on: self._set(control["pin"], control["on"] if on else control["off"]))

        def show(current):
            box.blockSignals(True)
            box.setChecked(current == control["on"])
            box.blockSignals(False)
        self._updaters[(control["pin"], control["kind"])] = show
        row.addWidget(box, stretch=1)

    def _choice(self, row, control, value):
        combo = QComboBox()
        combo.setStyleSheet(COMBO_STYLE)
        combo.setMinimumHeight(_ROW)
        port = ud.input_port(self._doc, control["pin"])
        combo.addItems(list(port.options))
        combo.setCurrentText(str(value))
        combo.textActivated.connect(lambda text: self._set(control["pin"], text))

        def show(current):
            combo.blockSignals(True)
            combo.setCurrentText(str(current))
            combo.blockSignals(False)
        self._updaters[(control["pin"], control["kind"])] = show
        row.addWidget(combo, stretch=1)

    def focus(self, pin):
        """Scroll to input `pin`'s control and outline it (a double tap on
        its mark in the Nodes view); False when it has none."""
        self.refresh()
        card = self._card_of.get(pin)
        if card is None:
            return False
        for other in self._card_of.values():
            other.setStyleSheet(_card_style(other.property("color")))
        card.setStyleSheet(_card_style(card.property("color"), focused=True))
        self._scroll.ensureWidgetVisible(card)
        return True

    # -- changes ----------------------------------------------------------------------------

    def _apply(self, change, done=""):
        from .node_view import edit_graph  # noqa: PLC0415

        try:
            error = edit_graph(self._plugin, change)
        except ValueError as exc:            # NodeError, UserDataError, or the design's
            self._say(str(exc), error=True)
            self.refresh()                  # the cards back to the saved values
            return False
        self._say(f"{error}  (the part shows the last graph that worked)" if error else done, error=bool(error))
        return True

    def _set(self, pin, value):
        """The input's value (checked by the graph), one Undo step."""
        if self._doc is not None and ud.current_value(self._doc, pin) == value:
            return

        def change(doc, _controls):
            ud.set_value(doc, pin, value)
        self._apply(change)

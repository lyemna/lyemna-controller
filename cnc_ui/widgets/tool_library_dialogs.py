# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Dialogs of the tool library: pick what to create, edit a bit, edit a
holder, and choose a tool's bit and holder.

They are modal and cover the main window's on-screen keyboard, so every
value is a button that asks for it in a prompt with its own keyboard (as
in the Settings dialog). Each dialog edits a copy and returns it checked
(validated()); nothing is saved here."""

from dataclasses import replace

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import tool_library as tl
from ..theme import (
    CHECKBOX_STYLE,
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_STYLE,
    COMBO_STYLE,
    DISABLED_TEXT,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    TEXT_MUTED,
)
from . import tool_graphics as tg
from .message_dialog import FramelessDialog, ask_text, dialog_button, title_label

_VALUE_BUTTON_STYLE = BUTTON_STYLE + (
    " QPushButton { text-align: right; padding: 2px 10px; font-size: 13px; }"
)
_PICK_STYLE = (
    "QToolButton {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
    "border-radius: 4px; padding: 4px; font-size: 12px;"
    "}"
    f"QToolButton:hover {{ background-color: {BUTTON_HOVER}; border: 1px solid {ACCENT}; }}"
)
_ICON = 28


def fmt(spec, value):
    """A value as shown on its button: no trailing zeros, with its unit."""
    text = f"{value:.{spec.decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text} {spec.unit}".strip() if spec.unit != "°" else f"{text}°"


def _label(text, style=None):
    label = QLabel(text)
    label.setStyleSheet(style or f"color: {TEXT_COLOR}; font-weight: 600; background: transparent;")
    return label


def _value_button(slot):
    btn = QPushButton()
    btn.setStyleSheet(_VALUE_BUTTON_STYLE)
    btn.setMinimumSize(130, 34)
    btn.clicked.connect(slot)
    return btn


def _combo():
    combo = QComboBox()
    combo.setStyleSheet(COMBO_STYLE)
    combo.setMinimumHeight(34)
    combo.setIconSize(QSize(_ICON, _ICON))
    return combo


# For the Settings dialog's Tools page, which looks the same.
combo_box = _combo
value_button = _value_button


def ask_number(parent, spec, value):
    """A new value for `spec` from a prompt, or None on Cancel."""
    return ask_text(parent, spec.label, f"{spec.label} ({spec.minimum:g} - {spec.maximum:g} {spec.unit}):",
                    f"{value:g}", "OK", lambda text: tl.parse_number(spec, text))


def ask_words(parent, label, value, limit=tl.MAX_TEXT):
    return ask_text(parent, label, f"{label}:", value, "OK",
                    lambda text: tl.check_text(text, label, limit))


def _button_row(dialog, confirm="Save"):
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addStretch(1)
    cancel = dialog_button("Cancel", "reject")
    cancel.clicked.connect(dialog.reject)
    row.addWidget(cancel)
    ok = dialog_button(confirm, "accept")
    row.addWidget(ok)
    return row, ok


class TypePickerDialog(FramelessDialog):
    """What to create: a bit of one of the types, by category, or a holder.
    `choice` is ("cutter", type key) or ("holder", None)."""

    def __init__(self, parent):
        super().__init__(parent, "New")
        self.choice = None
        layout = self.panel_layout
        layout.addWidget(title_label("New Bit or Holder"))
        for key, name in tl.CATEGORIES:
            types = [t for t in tl.CUTTER_TYPES if t.category == key]
            if not types:
                continue
            layout.addWidget(_label(name))
            layout.addLayout(self._grid([(t.name, tg.type_icon(t.key, 48), ("cutter", t.key))
                                         for t in types]))
        layout.addWidget(_label("Holders"))
        layout.addLayout(self._grid([("Holder", tg.holder_icon(tl.default_library().holder("er20-nut"), 48),
                                      ("holder", None))]))
        row, ok = _button_row(self)
        ok.hide()
        layout.addLayout(row)

    def _grid(self, items):
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (name, icon, choice) in enumerate(items):
            btn = QToolButton()
            btn.setText(name)
            btn.setIcon(icon)
            btn.setIconSize(QSize(48, 48))
            btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setStyleSheet(_PICK_STYLE)
            btn.setFixedSize(150, 86)
            btn.clicked.connect(lambda _c=False, c=choice: self._pick(c))
            grid.addWidget(btn, i // 4, i % 4)
        grid.setColumnStretch(4, 1)
        return grid

    def _pick(self, choice):
        self.choice = choice
        self.accept()


class CutterDialog(FramelessDialog):
    """Edit a bit: its type, sizes and catalogue data, with a side view
    that follows every change. `cutter` is the checked result on Save."""

    def __init__(self, parent, cutter, title="Bit"):
        super().__init__(parent, title)
        self.cutter = None
        self._cutter = cutter
        self._auto_name = cutter.name == tl.default_cutter_name(cutter)
        layout = self.panel_layout
        layout.addWidget(title_label(title))

        body = QHBoxLayout()
        body.setSpacing(16)
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(6)
        row = 0

        form.addWidget(_label("Type"), row, 0)
        self._type = _combo()
        for kind in tl.CUTTER_TYPES:
            self._type.addItem(tg.type_icon(kind.key, _ICON), kind.name, kind.key)
        self._type.setCurrentIndex(max(0, self._type.findData(cutter.type)))
        self._type.currentIndexChanged.connect(self._on_type)
        form.addWidget(self._type, row, 1)
        row += 1

        self._name_btn = self._text_row(form, row, "Name", "name")
        row += 1

        self._rows = {}
        for spec in tl.CUTTER_FIELDS:
            name = _label(f"{spec.label}")
            btn = _value_button(lambda _c=False, k=spec.key: self._edit_number(k))
            hint = _label(spec.help, f"color: {DISABLED_TEXT}; font-size: 11px; background: transparent;")
            hint.setWordWrap(True)
            form.addWidget(name, row, 0)
            form.addWidget(btn, row, 1)
            form.addWidget(hint, row + 1, 0, 1, 2)
            self._rows[spec.key] = (name, btn, hint)
            row += 2

        form.addWidget(_label("Material"), row, 0)
        self._material = _combo()
        for key, name in tl.MATERIALS:
            self._material.addItem(name, key)
        self._material.setCurrentIndex(max(0, self._material.findData(cutter.material)))
        self._material.currentIndexChanged.connect(
            lambda _i: self._set(material=self._material.currentData()))
        form.addWidget(self._material, row, 1)
        row += 1
        self._vendor_btn = self._text_row(form, row, "Vendor", "vendor")
        row += 1
        self._product_btn = self._text_row(form, row, "Product id", "product_id")
        row += 1
        form.setRowStretch(row, 1)

        form_widget = QWidget()
        form_widget.setLayout(form)
        form_widget.setStyleSheet("background: transparent;")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        scroll.setWidget(form_widget)
        scroll.setMinimumSize(430, 520)
        body.addWidget(scroll, stretch=1)

        self._preview = tg.ToolPreview()
        self._preview.setFixedSize(260, 520)
        body.addWidget(self._preview)
        layout.addLayout(body)

        self._error = _label("", f"color: {STATUS_HIGH}; background: transparent;")
        self._error.setWordWrap(True)
        layout.addWidget(self._error)
        buttons, ok = _button_row(self)
        ok.clicked.connect(self._on_save)
        layout.addLayout(buttons)
        self._refresh()

    def _text_row(self, form, row, label, key):
        form.addWidget(_label(label), row, 0)
        btn = _value_button(lambda _c=False: self._edit_text(label, key))
        btn.setStyleSheet(BUTTON_STYLE + " QPushButton { text-align: left; padding: 2px 10px; }")
        form.addWidget(btn, row, 1)
        return btn

    def _set(self, **changes):
        cutter = replace(self._cutter, **changes)
        if self._auto_name and "name" not in changes:
            cutter = replace(cutter, name=tl.default_cutter_name(cutter))
        self._cutter = cutter
        self._error.setText("")
        self._refresh()

    def _on_type(self, _index):
        self._set(type=self._type.currentData())

    def _edit_number(self, key):
        spec = tl.CUTTER_FIELD_BY_KEY[key]
        value = ask_number(self, spec, getattr(self._cutter, key))
        if value is not None:
            self._set(**{key: int(round(value)) if key == "flutes" else value})

    def _edit_text(self, label, key):
        value = ask_words(self, label, getattr(self._cutter, key))
        if value is not None:
            if key == "name":
                # An emptied name goes back to following the sizes.
                self._auto_name = not value
                value = value or tl.default_cutter_name(self._cutter)
            self._set(**{key: value})

    def _refresh(self):
        c = self._cutter
        kind = tl.TYPE_BY_KEY.get(c.type, tl.CUTTER_TYPES[0])
        shown = set(tl.COMMON_FIELDS) | set(kind.extra_fields)
        if not kind.has_flutes:
            shown.discard("flutes")
        for key, (name, btn, hint) in self._rows.items():
            visible = key in shown
            for widget in (name, btn, hint):
                widget.setVisible(visible)
            btn.setText(fmt(tl.CUTTER_FIELD_BY_KEY[key], getattr(c, key)))
        self._name_btn.setText(c.name or tl.default_cutter_name(c))
        self._vendor_btn.setText(c.vendor or "—")
        self._product_btn.setText(c.product_id or "—")
        try:
            self._preview.set_parts(tg.cutter_parts(c))
        except (ValueError, ZeroDivisionError):
            self._preview.set_parts([])

    def _on_save(self):
        try:
            self.cutter = self._cutter.validated()
        except tl.LibraryError as exc:
            self._error.setText(str(exc))
            return
        self.accept()


class HolderDialog(FramelessDialog):
    """Edit a holder: name, catalogue data and its outline as segments from
    the bottom face (where the bit comes out) upward."""

    def __init__(self, parent, holder, title="Holder"):
        super().__init__(parent, title)
        self.holder = None
        self._holder = holder
        layout = self.panel_layout
        layout.addWidget(title_label(title))

        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(6)
        top = QGridLayout()
        top.setHorizontalSpacing(12)
        top.setVerticalSpacing(6)
        self._text_buttons = {}
        for row, (label, key) in enumerate((("Name", "name"), ("Vendor", "vendor"),
                                            ("Product id", "product_id"))):
            top.addWidget(_label(label), row, 0)
            btn = _value_button(lambda _c=False, lb=label, k=key: self._edit_text(lb, k))
            btn.setStyleSheet(BUTTON_STYLE + " QPushButton { text-align: left; padding: 2px 10px; }")
            top.addWidget(btn, row, 1)
            self._text_buttons[key] = btn
        top.setColumnStretch(1, 1)
        left.addLayout(top)

        left.addWidget(_label("Segments, from the bottom face up"))
        self._segments = QGridLayout()
        self._segments.setHorizontalSpacing(6)
        self._segments.setVerticalSpacing(4)
        segment_widget = QWidget()
        segment_widget.setStyleSheet("background: transparent;")
        segment_widget.setLayout(self._segments)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        scroll.setWidget(segment_widget)
        scroll.setMinimumSize(470, 360)
        left.addWidget(scroll, stretch=1)
        add = QPushButton("Add Segment")
        add.setStyleSheet(BUTTON_STYLE)
        add.setMinimumHeight(34)
        add.clicked.connect(self._add_segment)
        left.addWidget(add)
        body.addLayout(left, stretch=1)

        self._preview = tg.ToolPreview()
        self._preview.setFixedSize(260, 460)
        body.addWidget(self._preview)
        layout.addLayout(body)

        self._error = _label("", f"color: {STATUS_HIGH}; background: transparent;")
        self._error.setWordWrap(True)
        layout.addWidget(self._error)
        buttons, ok = _button_row(self)
        ok.clicked.connect(self._on_save)
        layout.addLayout(buttons)
        self._refresh()

    def _set(self, **changes):
        self._holder = replace(self._holder, **changes)
        self._error.setText("")
        self._refresh()

    def _edit_text(self, label, key):
        value = ask_words(self, label, getattr(self._holder, key))
        if value is not None:
            self._set(**{key: value})

    def _edit_segment(self, index, spec):
        segments = list(self._holder.segments)
        value = ask_number(self, spec, getattr(segments[index], spec.key))
        if value is not None:
            segments[index] = replace(segments[index], **{spec.key: value})
            self._set(segments=tuple(segments))

    def _add_segment(self):
        if len(self._holder.segments) >= tl.MAX_SEGMENTS:
            self._error.setText(f"At most {tl.MAX_SEGMENTS} segments.")
            return
        last = self._holder.segments[-1] if self._holder.segments else None
        width = last.upper_diameter if last else 30.0
        self._set(segments=self._holder.segments + (tl.Segment(10.0, width, width),))

    def _remove_segment(self, index):
        segments = list(self._holder.segments)
        del segments[index]
        self._set(segments=tuple(segments))

    def _refresh(self):
        h = self._holder
        for key, btn in self._text_buttons.items():
            btn.setText(getattr(h, key) or "—")
        while self._segments.count():
            item = self._segments.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        muted = f"color: {TEXT_MUTED}; background: transparent;"
        for column, text in enumerate(("", "Height", "Lower Ø", "Upper Ø")):
            self._segments.addWidget(_label(text, muted), 0, column)
        for i, seg in enumerate(h.segments):
            self._segments.addWidget(_label(str(i + 1), muted), i + 1, 0)
            for column, spec in enumerate(tl.SEGMENT_FIELDS, start=1):
                btn = _value_button(lambda _c=False, n=i, s=spec: self._edit_segment(n, s))
                btn.setMinimumWidth(110)
                btn.setText(fmt(spec, getattr(seg, spec.key)))
                self._segments.addWidget(btn, i + 1, column)
            remove = QPushButton("✕")
            remove.setStyleSheet(STOP_BUTTON_STYLE)
            remove.setFixedSize(40, 34)
            remove.setEnabled(len(h.segments) > 1)
            remove.clicked.connect(lambda _c=False, n=i: self._remove_segment(n))
            self._segments.addWidget(remove, i + 1, 4)
        self._segments.setRowStretch(len(h.segments) + 1, 1)
        self._preview.set_parts(tg.holder_parts(h) if h.segments else [])

    def _on_save(self):
        try:
            self.holder = self._holder.validated()
        except tl.LibraryError as exc:
            self._error.setText(str(exc))
            return
        self.accept()


def fill_cutter_combo(combo, library, current, default_label=None):
    """Bits in `combo` (data: id); first a "default" entry (data "") when
    `default_label` is given."""
    combo.blockSignals(True)
    combo.clear()
    if default_label is not None:
        combo.addItem(default_label, "")
    for c in library.cutters:
        combo.addItem(tg.cutter_icon(c, _ICON), c.label, c.id)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    combo.blockSignals(False)


def fill_holder_combo(combo, library, current, default_label=None, none_label=None):
    combo.blockSignals(True)
    combo.clear()
    if default_label is not None:
        combo.addItem(default_label, "")
    if none_label is not None:
        combo.addItem(none_label, "")
    for h in library.holders:
        combo.addItem(tg.holder_icon(h, _ICON), h.label, h.id)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    combo.blockSignals(False)


class ToolSetupDialog(FramelessDialog):
    """The bit and holder of tool `number`, and its stickout. `setup` is
    the result; `use_bit_size` asks the caller to copy the bit's diameter
    and name into the tool table."""

    def __init__(self, parent, library, number, diameter):
        super().__init__(parent, f"T{number} Bit & Holder")
        self.setup = None
        self.use_bit_size = False
        self._library = library
        self._number = number
        self._diameter = diameter
        setup = library.setup(number)
        defaults = library.defaults
        layout = self.panel_layout
        layout.addWidget(title_label(f"T{number}: Bit & Holder"))

        body = QHBoxLayout()
        body.setSpacing(16)
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        default_bit = library.cutter(defaults.cutter)
        default_holder = library.holder(defaults.holder)
        form.addWidget(_label("Bit"), 0, 0)
        self._bit = _combo()
        fill_cutter_combo(self._bit, library, setup.cutter,
                          f"Default ({default_bit.label if default_bit else 'flat end mill'})")
        self._bit.currentIndexChanged.connect(lambda _i: self._refresh())
        form.addWidget(self._bit, 0, 1)

        form.addWidget(_label("Holder"), 1, 0)
        self._holder = _combo()
        fill_holder_combo(self._holder, library, setup.holder,
                          f"Default ({default_holder.label if default_holder else 'none'})")
        self._holder.currentIndexChanged.connect(lambda _i: self._refresh())
        form.addWidget(self._holder, 1, 1)

        form.addWidget(_label("Stickout"), 2, 0)
        stick_row = QHBoxLayout()
        self._stick_default = QCheckBox("Default")
        self._stick_default.setStyleSheet(CHECKBOX_STYLE)
        self._stick_default.setChecked(setup.stickout is None)
        self._stick_default.toggled.connect(lambda _on: self._refresh())
        stick_row.addWidget(self._stick_default)
        self._stickout = setup.stickout if setup.stickout is not None else defaults.stickout
        self._stick_btn = _value_button(self._edit_stickout)
        stick_row.addWidget(self._stick_btn, stretch=1)
        form.addLayout(stick_row, 2, 1)
        hint = _label(tl.STICKOUT_FIELD.help + ". The tool length offset still comes from "
                      "the tool table (TLS or touch off).",
                      f"color: {DISABLED_TEXT}; font-size: 11px; background: transparent;")
        hint.setWordWrap(True)
        form.addWidget(hint, 3, 0, 1, 2)

        self._use_size = QCheckBox("Set the tool's diameter and name to the bit's")
        self._use_size.setStyleSheet(CHECKBOX_STYLE)
        self._use_size.setChecked(True)
        form.addWidget(self._use_size, 4, 0, 1, 2)
        self._size_note = _label("", f"color: {TEXT_MUTED}; background: transparent;")
        self._size_note.setWordWrap(True)
        form.addWidget(self._size_note, 5, 0, 1, 2)
        form.setRowStretch(6, 1)
        form.setColumnStretch(1, 1)
        form_widget = QWidget()
        form_widget.setStyleSheet("background: transparent;")
        form_widget.setLayout(form)
        form_widget.setMinimumWidth(420)
        body.addWidget(form_widget, stretch=1)

        self._preview = tg.ToolPreview()
        self._preview.setFixedSize(260, 420)
        body.addWidget(self._preview)
        layout.addLayout(body)

        buttons, ok = _button_row(self)
        ok.clicked.connect(self._on_save)
        layout.addLayout(buttons)
        self._refresh()

    def _current_setup(self):
        stickout = None if self._stick_default.isChecked() else self._stickout
        return tl.ToolSetup(self._bit.currentData() or "", self._holder.currentData() or "", stickout)

    def _edit_stickout(self):
        value = ask_number(self, tl.STICKOUT_FIELD, self._stickout)
        if value is not None:
            self._stickout = value
            self._stick_default.setChecked(False)
            self._refresh()

    def _refresh(self):
        setup = self._current_setup()
        shown = self._stickout if setup.stickout is not None else self._library.defaults.stickout
        self._stick_btn.setText(fmt(tl.STICKOUT_FIELD, shown))
        bit = self._library.cutter(setup.cutter)
        self._use_size.setVisible(bit is not None)
        if bit is not None and abs(bit.diameter - self._diameter) > 1e-6:
            self._size_note.setText(
                f"The tool table says Ø{self._diameter:g} mm, the bit is Ø{bit.diameter:g} mm.")
        else:
            self._size_note.setText("")
        library = self._library.with_setup(self._number, setup)
        cutter, holder, stickout = library.resolve(self._number, self._diameter)
        self._preview.set_parts(tl.tool_outlines(cutter, holder, stickout))

    def _on_save(self):
        self.setup = self._current_setup()
        self.use_bit_size = self._use_size.isVisible() and self._use_size.isChecked()
        self.accept()

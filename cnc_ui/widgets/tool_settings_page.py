# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings dialog > Tools: the default bit, holder and stickout of the
tool library - what the 3D views draw for a tool that has none of its own
(and for an empty spindle). Pending until the dialog's Save.

The default bit is drawn at each tool's own diameter from the tool table,
so one default fits every tool; ncCam still reads such a tool's type from
its name."""

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .. import tool_library as tl
from .. import viewport_config
from ..theme import CHECKBOX_STYLE, DISABLED_TEXT, START_LINE_ORANGE, STATUS_HIGH, TEXT_COLOR
from . import tool_graphics as tg
from .tool_library_dialogs import (
    ask_number,
    combo_box as _combo,
    fill_cutter_combo,
    fill_holder_combo,
    fmt,
    value_button as _value_button,
)


class ToolSettingsPage(QWidget):
    # Saved tool transparency (percent), for both 3D views (main window).
    toolTransparencyChanged = Signal(int)
    # Saved "show the holder" choice, for both 3D views (main window).
    toolHolderShownChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        self._stickout = tl.Defaults.stickout

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)
        heading = QLabel("Tools")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)
        intro = QLabel(
            "The bit and holder the 3D views draw for a tool that has none of its own "
            "(Tools page > Bit & Holder). The default bit takes each tool's diameter from "
            "the tool table. Bits and holders are added on the Tools page's Library tab."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        root.addWidget(intro)

        body = QHBoxLayout()
        body.setSpacing(16)
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        bold = f"color: {TEXT_COLOR}; font-weight: 600;"
        form.addWidget(_styled("Default bit", bold), 0, 0)
        self._bit = _combo()
        self._bit.currentIndexChanged.connect(lambda _i: self._changed())
        form.addWidget(self._bit, 0, 1)
        form.addWidget(_styled("Default holder", bold), 1, 0)
        self._holder = _combo()
        self._holder.currentIndexChanged.connect(lambda _i: self._changed())
        form.addWidget(self._holder, 1, 1)
        form.addWidget(_styled("Default stickout", bold), 2, 0)
        self._stick_btn = _value_button(self._edit_stickout)
        form.addWidget(self._stick_btn, 2, 1)
        hint = _styled(f"{tl.STICKOUT_FIELD.help} ({tl.STICKOUT_FIELD.minimum:g} - "
                       f"{tl.STICKOUT_FIELD.maximum:g} mm). Drawing only: the tool length "
                       "offset still comes from the tool table.",
                       f"color: {DISABLED_TEXT}; font-size: 11px;")
        hint.setWordWrap(True)
        form.addWidget(hint, 3, 0, 1, 2)

        form.addWidget(_styled("Tool transparency", bold), 4, 0)
        slider_row = QHBoxLayout()
        self._transparency = QSlider(Qt.Horizontal)
        self._transparency.setRange(0, viewport_config.MAX_TOOL_TRANSPARENCY)
        self._transparency.setSingleStep(5)
        self._transparency.setPageStep(10)
        self._transparency.setMinimumHeight(34)
        self._transparency.valueChanged.connect(self._on_transparency)
        slider_row.addWidget(self._transparency, stretch=1)
        self._transparency_label = _styled("", f"color: {TEXT_COLOR}; min-width: 44px;")
        self._transparency_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        slider_row.addWidget(self._transparency_label)
        form.addLayout(slider_row, 4, 1)
        hint = _styled("How see-through the tool is in the machine's 3D view and ncCam's, so "
                       "the path under it shows. 0 % is solid.",
                       f"color: {DISABLED_TEXT}; font-size: 11px;")
        hint.setWordWrap(True)
        form.addWidget(hint, 5, 0, 1, 2)

        self._show_holder = QCheckBox("Show the holder in the 3D views")
        self._show_holder.setStyleSheet(CHECKBOX_STYLE)
        self._show_holder.setMinimumHeight(34)
        self._show_holder.toggled.connect(self._on_show_holder)
        form.addWidget(self._show_holder, 6, 0, 1, 2)
        hint = _styled("Off: only the bit is drawn, which leaves more of the part in sight.",
                       f"color: {DISABLED_TEXT}; font-size: 11px;")
        hint.setWordWrap(True)
        form.addWidget(hint, 7, 0, 1, 2)
        form.setColumnStretch(1, 1)
        form.setRowStretch(8, 1)
        body.addLayout(form, stretch=1)
        self._preview = tg.ToolPreview()
        self._preview.setFixedSize(220, 360)
        body.addWidget(self._preview)
        root.addLayout(body)

        self._message = QLabel("")
        self._message.setWordWrap(True)
        root.addWidget(self._message)
        root.addStretch(1)

    def bind(self, store):
        self._store = store
        store.changed.connect(self._on_library_changed)
        self.revert()

    def _on_library_changed(self, _library):
        self.revert()

    def _library(self):
        return self._store.library if self._store is not None else tl.default_library()

    def revert(self):
        """Drop pending edits and show the saved defaults."""
        library = self._library()
        fill_cutter_combo(self._bit, library, library.defaults.cutter, "Plain flat end mill")
        fill_holder_combo(self._holder, library, library.defaults.holder, none_label="No holder")
        self._stickout = library.defaults.stickout
        self._transparency.blockSignals(True)
        self._transparency.setValue(viewport_config.load_globals()["tool_transparency"])
        self._transparency.blockSignals(False)
        self._show_holder.blockSignals(True)
        self._show_holder.setChecked(viewport_config.load_globals()["show_tool_holder"])
        self._show_holder.blockSignals(False)
        self._show_message("")
        self._refresh()

    def reset_to_defaults(self):
        """The built-in library's default bit, holder and stickout (when
        this library has them), default transparency, holder hidden;
        applied with Save."""
        defaults = tl.default_library().defaults
        for combo, wanted in ((self._bit, defaults.cutter), (self._holder, defaults.holder)):
            index = combo.findData(wanted)
            combo.setCurrentIndex(index if index >= 0 else 0)
        self._stickout = defaults.stickout
        self._transparency.blockSignals(True)
        self._transparency.setValue(viewport_config.DEFAULT_GLOBALS["tool_transparency"])
        self._transparency.blockSignals(False)
        self._show_holder.blockSignals(True)
        self._show_holder.setChecked(viewport_config.DEFAULT_GLOBALS["show_tool_holder"])
        self._show_holder.blockSignals(False)
        self._changed()

    def _on_transparency(self, _value):
        self._changed()

    def _on_show_holder(self, _checked):
        self._changed()

    def _defaults(self):
        return tl.Defaults(self._bit.currentData() or "", self._holder.currentData() or "",
                           self._stickout)

    def _changed(self):
        self._show_message("Changed values are saved with Save.", START_LINE_ORANGE)
        self._refresh()

    def _edit_stickout(self):
        value = ask_number(self, tl.STICKOUT_FIELD, self._stickout)
        if value is not None:
            self._stickout = value
            self._changed()

    def _refresh(self):
        self._stick_btn.setText(fmt(tl.STICKOUT_FIELD, self._stickout))
        percent = self._transparency.value()
        self._transparency_label.setText(f"{percent} %")
        library = replace(self._library(), defaults=self._defaults(), tools={})
        cutter, holder, stickout = library.resolve(0, 0.0)
        if not self._show_holder.isChecked():
            holder = None
        self._preview.set_parts(tl.tool_outlines(cutter, holder, stickout))
        self._preview.set_opacity(viewport_config.tool_opacity(percent))

    def save(self):
        """Apply the pending defaults and transparency; False (reason
        shown) when they can't be saved."""
        percent = viewport_config.clamp_tool_transparency(self._transparency.value())
        if percent != viewport_config.load_globals()["tool_transparency"]:
            viewport_config.save_globals({"tool_transparency": percent})
            self.toolTransparencyChanged.emit(percent)
        shown = self._show_holder.isChecked()
        if shown != viewport_config.load_globals()["show_tool_holder"]:
            viewport_config.save_globals({"show_tool_holder": shown})
            self.toolHolderShownChanged.emit(shown)
        if self._store is None:
            return True
        library = self._library()
        defaults = self._defaults()
        if defaults == library.defaults:
            self.revert()
            return True
        try:
            self._store.update(replace(library, defaults=defaults))
        except tl.LibraryError as exc:
            self._show_message(str(exc), STATUS_HIGH)
            return False
        self.revert()
        return True

    def _show_message(self, text, color=TEXT_COLOR):
        self._message.setText(text)
        self._message.setStyleSheet(f"color: {color}; font-weight: 600;")


def _styled(text, style):
    label = QLabel(text)
    label.setStyleSheet(style)
    return label

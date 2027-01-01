# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Zones section (sidebar): areas the tool must never enter - a vise,
the tool length sensor, the ATC rack, a rotary axis, clamps, any keepout.

Top: the Machine page's own jog section, lent while this page is open (to
bring the spindle to a zone's corners), hidden until the Jog switch shows
it, and the tool tip position.
Middle: the zone list (3D = shown in the 3D view, Grid = only its
footprint there, On/Off = protection),
+ Draw zone (drag on the map, which takes the 3D view's place in the left
column) and + Add. Bottom: the selected zone's settings and the clearance
kept from every zone.

Each change is saved at once through the zone store (validated; a value
that doesn't fit is refused with the reason). What the zones do: a program
that enters one is refused at Play (3D view), and jogs stop at their edge
(zone_guard.py). The UI is not a safety device.

Values are buttons that ask for the number in a prompt with its own
keyboard, like the settings pages.
"""

import math
import threading
from dataclasses import replace
from functools import partial

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import zones
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_STYLE,
    COMBO_STYLE,
    DISABLED_TEXT,
    PANEL_BG,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
    ZONE_COLORS,
    ZONE_FILL_OPACITY,
)
from .file_browser_dialog import FileBrowserDialog
from .message_dialog import ask_confirm, ask_text

_BUTTON_H = 40
# A STEP file this big is likely a detailed vendor model: minutes to convert.
_BIG_STEP_BYTES = 3 * 1024 * 1024
_VALUE_STYLE = BUTTON_STYLE + " QPushButton { text-align: right; padding: 2px 10px; font-size: 13px; }"
_ROW_STYLE = (
    "QFrame#zoneRow {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 6px;"
    "}"
    f"QFrame#zoneRow[selected=\"true\"] {{ border: 2px solid {ACCENT}; }}"
)
_MODEL_CHOICES = (("Built-in model", zones.MODEL_BUILTIN), ("No model", zones.MODEL_NONE))


def _heading(text):
    label = QLabel(text)
    label.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;")
    return label


def _caption(text):
    label = QLabel(text)
    label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 600;")
    return label


def _swatch(kind, enabled=True, size=26):
    """A small hatched square in the zone type's colour."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    color = QColor(ZONE_COLORS[kind] if enabled else DISABLED_TEXT)
    fill = QColor(color)
    fill.setAlphaF(ZONE_FILL_OPACITY)
    painter.fillRect(1, 1, size - 2, size - 2, fill)
    painter.fillRect(1, 1, size - 2, size - 2, QBrush(color, Qt.BDiagPattern))
    painter.setPen(color)
    painter.drawRect(1, 1, size - 3, size - 3)
    painter.end()
    return pixmap


def _parse_mm(text):
    try:
        value = float(text.replace(",", ".").strip())
    except ValueError:
        raise ValueError("Type a number in mm.") from None
    if not math.isfinite(value):
        raise ValueError("Type a number in mm.")
    return value


class _StepJob(QObject):
    """Carries a STEP conversion's result from its thread back to the UI
    (a queued signal: the page's slot runs on the UI thread)."""

    done = Signal(str, str, str)   # zone name, model name, error or note

    def finish(self, zone_name, model, error):
        try:
            self.done.emit(zone_name, model, error)
        except RuntimeError:
            pass   # the page was rebuilt (new theme) meanwhile


class _ZoneRow(QFrame):
    """One zone in the list: swatch, name, type and size, On/Off."""

    def __init__(self, page, index, zone):
        super().__init__()
        self.setObjectName("zoneRow")
        self.setStyleSheet(_ROW_STYLE)
        self._page, self._index = page, index
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        swatch = QLabel()
        swatch.setPixmap(_swatch(zone.kind, zone.enabled))
        layout.addWidget(swatch)
        text = QLabel(
            f"<b style='color:{TEXT_STRONG}'>{zone.name}</b><br>"
            f"<span style='color:{TEXT_MUTED}'>{zone.label} · {zone.width:.1f} × {zone.depth:.1f} mm"
            f"{'' if zone.z_top is None else f' · top Z {zone.z_top:.1f}'}</span>"
        )
        text.setTextFormat(Qt.RichText)
        layout.addWidget(text, stretch=1)
        shown = QPushButton("3D")
        shown.setCheckable(True)
        shown.setChecked(zone.visible)
        shown.setFixedSize(56, 34)
        shown.setStyleSheet(TOGGLE_STYLE)
        shown.setToolTip("Show the zone in the 3D view")
        shown.toggled.connect(lambda on: page.set_visible(index, on))
        layout.addWidget(shown)
        footprint = QPushButton("Grid")
        footprint.setCheckable(True)
        footprint.setChecked(zone.footprint_only)
        footprint.setFixedSize(56, 34)
        footprint.setStyleSheet(TOGGLE_STYLE)
        footprint.setToolTip("3D view: show only the zone's footprint on the grid (no box, no model)")
        footprint.toggled.connect(lambda on: page.set_footprint_only(index, on))
        layout.addWidget(footprint)
        toggle = QPushButton("On" if zone.enabled else "Off")
        toggle.setCheckable(True)
        toggle.setChecked(zone.enabled)
        toggle.setFixedSize(64, 34)
        toggle.setStyleSheet(TOGGLE_STYLE)
        toggle.setToolTip("Protection: jogs stop at the zone and programs entering it are refused")
        toggle.toggled.connect(lambda on: page.set_enabled(index, on))
        layout.addWidget(toggle)

    def mousePressEvent(self, event):
        self._page.select(self._index)
        super().mousePressEvent(event)


class ZonesPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        self._guard = None
        self._bridge = None
        self._map = None
        self._atc = None
        self._tls = None
        # Returns ncCam's stock size (W, D, H) or None (set_stock_source).
        self._stock_source = None
        self._selected = -1

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(8)

        # The Machine page's jog section sits here while the section is open
        # (host_jog / the main window gives it back on leaving).
        self._jog_slot = QVBoxLayout()
        self._jog_slot.setContentsMargins(0, 0, 0, 0)
        root.addLayout(self._jog_slot)
        self._jog_frame = None
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        # Hidden by default: the zone list and settings get the room; the
        # jog is only needed to teach corners.
        self._jog_btn = QPushButton("Jog")
        self._jog_btn.setCheckable(True)
        self._jog_btn.setChecked(False)
        self._jog_btn.setMinimumSize(80, _BUTTON_H)
        self._jog_btn.setStyleSheet(TOGGLE_STYLE)
        self._jog_btn.setToolTip("Show or hide the jog buttons")
        self._jog_btn.toggled.connect(self._show_jog)
        top_row.addWidget(self._jog_btn)
        top_row.addStretch(1)
        self._position = QLabel("Tool tip  X —   Y —   Z —")
        self._position.setStyleSheet(f"color: {TEXT_STRONG}; font-family: monospace; font-size: 14px;")
        top_row.addWidget(self._position)
        root.addLayout(top_row)
        root.addWidget(self._build_list_header())
        self._list = QVBoxLayout()
        self._list.setSpacing(6)
        root.addLayout(self._list)
        root.addWidget(self._build_editor())
        root.addWidget(self._build_vise_box())
        root.addWidget(self._build_global())

        self._status = QLabel("")
        self._status.setWordWrap(True)
        root.addWidget(self._status)
        root.addStretch(1)
        self._refresh()

    # -- building -------------------------------------------------------

    def _build_list_header(self):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 6, 0, 0)
        self._count = _caption("ZONES (0)")
        layout.addWidget(self._count)
        layout.addStretch(1)
        self._kind_combo = QComboBox()
        for kind, (label, _size, _h) in zones.KINDS.items():
            self._kind_combo.addItem(label, kind)
        self._kind_combo.setStyleSheet(COMBO_STYLE)
        self._kind_combo.setMinimumHeight(_BUTTON_H)
        self._kind_combo.setToolTip("Type of the next zone")
        layout.addWidget(self._kind_combo)
        self._draw_btn = QPushButton("+ Draw zone")
        self._draw_btn.setCheckable(True)
        self._draw_btn.setMinimumHeight(_BUTTON_H)
        self._draw_btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { font-weight: 700; padding: 4px 14px; }")
        self._draw_btn.toggled.connect(self._set_draw_mode)
        layout.addWidget(self._draw_btn)
        add = QPushButton("+ Add")
        add.setMinimumHeight(_BUTTON_H)
        add.setStyleSheet(BUTTON_STYLE + " QPushButton { padding: 4px 14px; }")
        add.setToolTip("Add a zone of this type in the middle of the travel")
        add.clicked.connect(self._add_default)
        layout.addWidget(add)
        return row

    def _build_editor(self):
        self._editor = QFrame()
        self._editor.setStyleSheet(f"QFrame {{ background-color: {PANEL_BG}; border-radius: 6px; }}")
        grid = QGridLayout(self._editor)
        grid.setContentsMargins(10, 8, 10, 10)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self._fields = {}

        def value_button(key, row, col, span=1):
            btn = QPushButton("")
            btn.setMinimumHeight(_BUTTON_H)
            btn.setStyleSheet(_VALUE_STYLE)
            btn.clicked.connect(lambda: self._edit_value(key))
            grid.addWidget(btn, row, col, 1, span)
            self._fields[key] = btn

        grid.addWidget(_caption("NAME"), 0, 0)
        grid.addWidget(_caption("TYPE"), 0, 2)
        value_button("name", 1, 0, 2)
        self._type_combo = QComboBox()
        for kind, (label, _size, _h) in zones.KINDS.items():
            self._type_combo.addItem(label, kind)
        self._type_combo.setStyleSheet(COMBO_STYLE)
        self._type_combo.setMinimumHeight(_BUTTON_H)
        self._type_combo.activated.connect(self._set_kind)
        grid.addWidget(self._type_combo, 1, 2, 1, 2)

        for row, (axis, low, high) in ((2, ("X", "x_min", "x_max")), (4, ("Y", "y_min", "y_max"))):
            grid.addWidget(_caption(f"{axis} FROM"), row, 0)
            grid.addWidget(_caption(f"{axis} TO"), row, 1)
            value_button(low, row + 1, 0)
            value_button(high, row + 1, 1)
        corner1 = QPushButton("Corner 1 = spindle")
        corner2 = QPushButton("Corner 2 = spindle")
        for btn, which, row in ((corner1, 1, 3), (corner2, 2, 5)):
            btn.setMinimumHeight(_BUTTON_H)
            btn.setStyleSheet(BUTTON_STYLE)
            btn.setToolTip("Set this corner of the zone where the tool tip is now")
            btn.clicked.connect(lambda _c, w=which: self._teach_corner(w))
            grid.addWidget(btn, row, 2, 1, 2)

        grid.addWidget(_caption("HEIGHT"), 6, 0)
        self._full_height = QPushButton("Full height")
        self._full_height.setCheckable(True)
        self._full_height.setMinimumHeight(_BUTTON_H)
        self._full_height.setStyleSheet(TOGGLE_STYLE)
        self._full_height.setToolTip("On: the spindle may not pass over the zone at any height")
        self._full_height.toggled.connect(self._set_full_height)
        grid.addWidget(self._full_height, 7, 0)
        # A vise has no full height (its jaws need a top Z): in that place,
        # "On the table" puts its jaw top at the table + the vise height.
        self._on_table = QPushButton("On the table")
        self._on_table.setCheckable(True)
        self._on_table.setMinimumHeight(_BUTTON_H)
        self._on_table.setStyleSheet(TOGGLE_STYLE)
        self._on_table.setToolTip("The vise stands on the table: its Top Z is the table's Z "
                                  "(lowest Z of the travel) + the vise height")
        self._on_table.clicked.connect(self._set_on_table)
        grid.addWidget(self._on_table, 7, 0)
        value_button("z_top", 7, 1)
        teach_z = QPushButton("Top Z = tool tip")
        teach_z.setMinimumHeight(_BUTTON_H)
        teach_z.setStyleSheet(BUTTON_STYLE)
        teach_z.setToolTip("Touch the top of the obstacle with the tool, then tap")
        teach_z.clicked.connect(self._teach_top)
        grid.addWidget(teach_z, 7, 2, 1, 2)

        self._fit_btn = QPushButton("")
        self._fit_btn.setMinimumHeight(_BUTTON_H)
        self._fit_btn.setStyleSheet(BUTTON_STYLE)
        self._fit_btn.clicked.connect(self._fit)
        grid.addWidget(self._fit_btn, 8, 0, 1, 4)

        grid.addWidget(_caption("3D MODEL"), 9, 0)
        self._model_combo = QComboBox()
        self._model_combo.setStyleSheet(COMBO_STYLE)
        self._model_combo.setMinimumHeight(_BUTTON_H)
        self._model_combo.activated.connect(self._set_model)
        grid.addWidget(self._model_combo, 10, 0, 1, 2)
        load = self._load_btn = QPushButton("Load model…")
        load.setMinimumHeight(_BUTTON_H)
        load.setStyleSheet(BUTTON_STYLE)
        load.setToolTip("Show your own model of this fixture in the 3D view (STL or STEP, mm)")
        load.clicked.connect(self._load_model)
        grid.addWidget(load, 10, 2)

        delete = QPushButton("Delete zone")
        delete.setMinimumHeight(_BUTTON_H)
        delete.setStyleSheet(STOP_BUTTON_STYLE)
        delete.clicked.connect(self._delete)
        grid.addWidget(delete, 10, 3)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        return self._editor

    def _build_vise_box(self):
        """A vise's own settings: its size (standard or typed), the opening
        between the jaws (the tool may go down there, to the jaw floor),
        and the stock held in it (shown in 3D; jogs stop at it)."""
        self._vise_box = QFrame()
        self._vise_box.setStyleSheet(f"QFrame {{ background-color: {PANEL_BG}; border-radius: 6px; }}")
        grid = QGridLayout(self._vise_box)
        grid.setContentsMargins(10, 8, 10, 10)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)

        def value_button(key, row, col):
            btn = QPushButton("")
            btn.setMinimumHeight(_BUTTON_H)
            btn.setStyleSheet(_VALUE_STYLE)
            btn.clicked.connect(partial(self._edit_value, key))
            grid.addWidget(btn, row, col)
            self._fields[key] = btn

        grid.addWidget(_caption("VISE SIZE"), 0, 0, 1, 4)
        # One segmented row, like the 3D view's Top / Front / Side: exactly
        # one is checked, Custom when the values match no standard size.
        sizes = QHBoxLayout()
        sizes.setContentsMargins(0, 0, 0, 0)
        sizes.setSpacing(0)
        self._size_group = QButtonGroup(self)
        self._size_group.setExclusive(True)
        self._size_buttons = {}
        keys = list(zones.VISE_SIZES) + ["custom"]
        for i, key in enumerate(keys):
            # Named in mm until bind() knows the machine's unit.
            btn = QPushButton("Custom" if key == "custom" else zones.vise_size_label(key))
            btn.setCheckable(True)
            btn.setMinimumHeight(_BUTTON_H)
            radius = ("border-top-left-radius: 4px; border-bottom-left-radius: 4px;" if i == 0 else
                      "border-top-right-radius: 4px; border-bottom-right-radius: 4px;"
                      if i == len(keys) - 1 else "")
            btn.setStyleSheet(TOGGLE_STYLE + "QPushButton, QPushButton:checked, QPushButton:hover "
                              f"{{ border-radius: 0px; {radius} }}")
            if key == "custom":
                btn.setToolTip("Your own vise: change any value below")
                btn.clicked.connect(self._on_custom_size)
            else:
                btn.setToolTip("Standard vise, named by its jaw width: sets the footprint from "
                               "its handle-end corner, the height and the jaws")
                btn.clicked.connect(partial(self._set_vise_size, key))
            self._size_group.addButton(btn)
            sizes.addWidget(btn, stretch=1)
            self._size_buttons[key] = btn
        grid.addLayout(sizes, 1, 0, 1, 4)

        for col, (key, caption) in enumerate((
                ("vise_opening", "OPENING"), ("vise_jaw_width", "JAW WIDTH"),
                ("vise_jaw_height", "JAW HEIGHT"), ("vise_height", "VISE HEIGHT"))):
            grid.addWidget(_caption(caption), 2, col)
            value_button(key, 3, col)

        grid.addWidget(_caption("PARALLELS"), 4, 0, 1, 2)
        grid.addWidget(_caption("PARALLEL HEIGHT"), 4, 2, 1, 2)
        self._parallels_btn = QPushButton("Parallels")
        self._parallels_btn.setCheckable(True)
        self._parallels_btn.setMinimumHeight(_BUTTON_H)
        self._parallels_btn.setStyleSheet(TOGGLE_STYLE)
        self._parallels_btn.setToolTip("On: two parallels against the jaws; the stock sits on them")
        self._parallels_btn.clicked.connect(self._set_parallels)
        grid.addWidget(self._parallels_btn, 5, 0)
        value_button("vise_parallel_height", 5, 2)

        grid.addWidget(_caption("STOCK IN THE VISE"), 6, 0, 1, 2)
        grid.addWidget(_caption("STOCK WIDTH"), 6, 2)
        grid.addWidget(_caption("STOCK HEIGHT"), 6, 3)
        self._stock_btn = QPushButton("Stock")
        self._stock_btn.setCheckable(True)
        self._stock_btn.setMinimumHeight(_BUTTON_H)
        self._stock_btn.setStyleSheet(TOGGLE_STYLE)
        self._stock_btn.setToolTip("On: the stock between the jaws shows in 3D and jogs stop at it")
        self._stock_btn.clicked.connect(self._set_stock)
        grid.addWidget(self._stock_btn, 7, 0)
        from_ncam = self._from_ncam_btn = QPushButton("From ncCam")
        from_ncam.setMinimumHeight(_BUTTON_H)
        from_ncam.setStyleSheet(BUTTON_STYLE)
        from_ncam.setToolTip("Opening, stock width and height from the stock set in ncCam")
        from_ncam.clicked.connect(self._stock_from_ncam)
        grid.addWidget(from_ncam, 7, 1)
        value_button("vise_stock_width", 7, 2)
        value_button("vise_stock_height", 7, 3)

        hint = QLabel("The tool may go down between the jaws, to the jaw floor, and keeps the "
                      "clearance from the jaws and the parallels. Jogs stop at the stock; "
                      "programs may cut it.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        grid.addWidget(hint, 8, 0, 1, 4)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        self._vise_box.hide()
        return self._vise_box

    def _build_global(self):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 4, 0, 0)
        label = QLabel("Clearance kept from every zone (plus the tool radius)")
        label.setStyleSheet(f"color: {TEXT_COLOR};")
        label.setWordWrap(True)
        layout.addWidget(label, stretch=1)
        self._clearance = QPushButton("")
        self._clearance.setMinimumSize(110, _BUTTON_H)
        self._clearance.setStyleSheet(_VALUE_STYLE)
        self._clearance.clicked.connect(lambda: self._edit_value("clearance"))
        layout.addWidget(self._clearance)
        return row

    # -- binding --------------------------------------------------------

    def bind(self, bridge, store, guard, atc_store, tls_store):
        self._bridge, self._store, self._guard = bridge, store, guard
        self._atc, self._tls = atc_store, tls_store
        store.changed.connect(self._on_settings)
        bridge.machinePositionChanged.connect(self._on_position)
        units_of = getattr(bridge, "machine_linear_units", None)
        units = units_of() if callable(units_of) else "mm"
        for key in zones.VISE_SIZES:
            self._size_buttons[key].setText(zones.vise_size_label(key, units))
        bridge.axisLimitsChanged.connect(self._on_limits)
        self._on_settings(store.settings)
        if store.limits:
            self._on_limits(store.limits)

    def set_stock_source(self, source):
        """`source()`: ncCam's stock size (W, D, H) in mm, or None."""
        self._stock_source = source

    def set_map(self, zone_map):
        self._map = zone_map
        zone_map.zoneSelected.connect(self._on_map_selected)
        zone_map.zoneEdited.connect(self._on_map_edited)
        zone_map.zoneDrawn.connect(self._on_map_drawn)

    def host_jog(self, frame):
        """Take the Machine page's jog section in at the top of this page,
        shown or hidden by the Jog switch."""
        self._jog_frame = frame
        self._jog_slot.addWidget(frame)
        frame.setVisible(self._jog_btn.isChecked())

    def _show_jog(self, on):
        # Only while the frame is still here: the Machine page shows it
        # again itself when it takes it back.
        frame = self._jog_frame
        if frame is not None and self._jog_slot.indexOf(frame) >= 0:
            frame.setVisible(bool(on))

    def leave(self):
        """The section was left: stop drawing."""
        self._draw_btn.setChecked(False)

    # -- state ----------------------------------------------------------

    def _settings(self):
        return self._store.settings if self._store is not None else zones.ZoneSettings()

    def _zone(self):
        items = self._settings().zones
        return items[self._selected] if 0 <= self._selected < len(items) else None

    def _on_settings(self, settings):
        if self._selected >= len(settings.zones):
            self._selected = len(settings.zones) - 1
        if self._map is not None:
            self._map.set_settings(settings)
            self._map.set_selected(self._selected)
        self._refresh()

    def _on_limits(self, limits):
        if self._map is not None:
            self._map.set_limits(limits)

    def _on_position(self, *_xyz):
        tip = self._guard.tip() if self._guard is not None else None
        if tip is None:
            return
        self._position.setText(f"Tool tip  X {tip[0]:.3f}   Y {tip[1]:.3f}   Z {tip[2]:.3f}")
        if self._map is not None:
            self._map.set_spindle(tip[0], tip[1])

    def select(self, index):
        self._selected = index
        if self._map is not None:
            self._map.set_selected(index)
        self._refresh()

    def _on_map_selected(self, index):
        self._selected = index
        self._refresh()

    def _refresh(self):
        settings = self._settings()
        while self._list.count():
            widget = self._list.takeAt(0).widget()
            if widget is not None:
                # Off the page now, not at the next event-loop pass (it may
                # be the row whose On/Off button was just tapped).
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        for i, zone in enumerate(settings.zones):
            row = _ZoneRow(self, i, zone)
            row.setProperty("selected", i == self._selected)
            row.style().unpolish(row)
            row.style().polish(row)
            self._list.addWidget(row)
        if not settings.zones:
            empty = QLabel("No zones yet. Pick a type, then + Draw zone and drag on the map.")
            empty.setStyleSheet(f"color: {TEXT_MUTED};")
            empty.setWordWrap(True)
            self._list.addWidget(empty)
        self._count.setText(f"ZONES ({len(settings.zones)})")
        self._clearance.setText(f"{settings.clearance:.1f} mm")

        zone = self._zone()
        self._editor.setEnabled(zone is not None)
        self._refresh_vise(zone)
        if zone is None:
            for btn in self._fields.values():
                btn.setText("")
            self._fit_btn.hide()
            return
        self._fields["name"].setText(zone.name)
        for key in ("x_min", "x_max", "y_min", "y_max"):
            self._fields[key].setText(f"{getattr(zone, key):.1f} mm")
        self._fields["z_top"].setText("—" if zone.z_top is None else f"Top Z {zone.z_top:.1f}")
        self._fields["z_top"].setEnabled(zone.z_top is not None)
        self._full_height.blockSignals(True)
        self._full_height.setChecked(zone.z_top is None)
        self._full_height.blockSignals(False)
        is_vise = zone.kind == "vise"
        self._full_height.setVisible(not is_vise)
        self._on_table.setVisible(is_vise)
        limits = self._store.limits if self._store is not None else None
        self._on_table.setChecked(is_vise and zone.vise_on_table)
        self._on_table.setEnabled(zones.table_z(limits) is not None or zone.vise_on_table)
        self._type_combo.setCurrentIndex(self._type_combo.findData(zone.kind))
        fit = {"atc": "Fit to the ATC rack (all pockets)", "tls": "Fit to the tool length sensor"}
        self._fit_btn.setVisible(zone.kind in fit)
        self._fit_btn.setText(fit.get(zone.kind, ""))
        self._model_combo.clear()
        for label, value in _MODEL_CHOICES:
            self._model_combo.addItem(label, value)
        if zone.model not in (zones.MODEL_NONE, zones.MODEL_BUILTIN):
            self._model_combo.addItem(f"Model: {zone.model}", zone.model)
        self._model_combo.setCurrentIndex(self._model_combo.findData(zone.model))

    def _refresh_vise(self, zone):
        is_vise = zone is not None and zone.kind == "vise"
        self._vise_box.setVisible(is_vise)
        if not is_vise:
            return
        length, width = max(zone.width, zone.depth), min(zone.width, zone.depth)
        matched = None
        for key, (_label, s_len, s_width, s_height, s_jaw_h) in zones.VISE_SIZES.items():
            same = (abs(length - s_len) < 0.5 and abs(width - s_width) < 0.5
                    and abs(zone.vise_height - s_height) < 0.5 and abs(zone.vise_jaw_height - s_jaw_h) < 0.5)
            matched = matched or (key if same else None)
        self._size_buttons[matched or "custom"].setChecked(True)
        self._fields["vise_opening"].setText("Closed" if zone.vise_opening <= 0 else f"{zone.vise_opening:.1f} mm")
        self._fields["vise_jaw_width"].setText(f"{zones.vise_jaw_width(zone):.1f} mm")
        for key in ("vise_jaw_height", "vise_height"):
            self._fields[key].setText(f"{getattr(zone, key):.1f} mm")
        self._parallels_btn.setChecked(zone.vise_parallels)
        self._fields["vise_parallel_height"].setText(
            "—" if zone.vise_parallel_height <= 0 else f"{zone.vise_parallel_height:.1f} mm")
        self._stock_btn.setChecked(zone.vise_stock)
        self._fields["vise_stock_width"].setText(
            "Jaw width" if zone.vise_stock_width <= 0 else f"{zone.vise_stock_width:.1f} mm")
        self._fields["vise_stock_height"].setText(
            "—" if zone.vise_stock_height <= 0 else f"{zone.vise_stock_height:.1f} mm")
        # An opening needs a top Z to measure the jaws from.
        has_top = zone.z_top is not None
        self._fields["vise_opening"].setEnabled(has_top)
        self._stock_btn.setEnabled(has_top)
        self._parallels_btn.setEnabled(has_top)
        self._fields["vise_parallel_height"].setEnabled(zone.vise_parallels)
        self._from_ncam_btn.setEnabled(has_top and self._stock_source is not None)
        for key in ("vise_stock_width", "vise_stock_height"):
            self._fields[key].setEnabled(zone.vise_stock)

    def _on_custom_size(self, _checked=False):
        # Nothing to set: the values make the vise custom. A standard vise
        # stays checked as such until a value changes.
        self._refresh()

    def _set_vise_size(self, key, _checked=False):
        zone = self._zone()
        if zone is not None:
            self._apply(lambda: self._store.set_zone(self._selected, zones.vise_sized(zone, key)))
        self._refresh()

    def _set_on_table(self, _checked=False):
        """The vise's base on the machine base: the store keeps its Top Z
        at the table + its height (zones.on_table), through size and height
        changes. Tapped again: off, the Top Z stays where it is."""
        zone = self._zone()
        if zone is None:
            return
        limits = self._store.limits if self._store is not None else None
        if zone.vise_on_table:
            self._change_zone(vise_on_table=False)
            self._report("Off: the Top Z stays where it is; set it with Top Z = tool tip.")
        elif zones.table_z(limits) is None:
            self._report("The machine's Z travel is not known yet.", error=True)
        else:
            self._change_zone(vise_on_table=True)
            top = self._zone().z_top
            self._report(f"Top Z {top:.1f}: the table (Z {zones.table_z(limits):.1f}) + the vise "
                         f"height {zone.vise_height:.1f} mm. For the exact height, touch the jaw top "
                         "and tap Top Z = tool tip.")
        self._refresh()

    def _set_parallels(self, on):
        zone = self._zone()
        if zone is None:
            return
        changes = {"vise_parallels": bool(on)}
        if on and not 1.0 <= zone.vise_parallel_height < zone.vise_jaw_height:
            # A first set: half the jaw height, so the stock is still clamped.
            changes["vise_parallel_height"] = round(zone.vise_jaw_height / 2.0, 1)
        self._change_zone(**changes)
        self._refresh()

    def _set_stock(self, on):
        zone = self._zone()
        if zone is None:
            return
        changes = {"vise_stock": bool(on)}
        if on and zone.vise_stock_height <= 0:
            # A first stock: as high as the jaws, until it is measured.
            changes["vise_stock_height"] = zone.vise_jaw_height
        self._change_zone(**changes)
        self._refresh()

    def _stock_from_ncam(self):
        zone = self._zone()
        if zone is None or self._stock_source is None:
            return
        size = self._stock_source()
        if size is None:
            self._report("Set a stock in ncCam first (Stock step), then tap From ncCam.", error=True)
            return
        if self._apply(lambda: self._store.set_zone(self._selected, zones.stock_from_ncam(zone, size))):
            self._report(f"Opening {zones.opening_from_stock(zone, size):.1f} mm, stock from ncCam.")

    def _report(self, message, error=False):
        self._status.setStyleSheet(f"color: {STATUS_HIGH if error else TEXT_COLOR};")
        self._status.setText(message)

    def _apply(self, action):
        """Run a store change; a refusal is shown, not raised."""
        if self._store is None:
            return False
        try:
            action()
        except ValueError as exc:
            self._report(str(exc), error=True)
            return False
        self._report("")
        return True

    def _change_zone(self, **changes):
        zone = self._zone()
        if zone is not None:
            if "z_top" in changes and zone.kind == "vise":
                # A measured or typed Top Z: the vise no longer follows the table.
                changes.setdefault("vise_on_table", False)
            new = replace(zone, **changes)
            self._apply(lambda: self._store.set_zone(self._selected, new))

    # -- list actions ---------------------------------------------------

    def set_enabled(self, index, on):
        zones_ = self._settings().zones
        if 0 <= index < len(zones_):
            self._apply(lambda: self._store.set_zone(index, replace(zones_[index], enabled=bool(on))))

    def set_visible(self, index, on):
        zones_ = self._settings().zones
        if 0 <= index < len(zones_):
            self._apply(lambda: self._store.set_zone(index, replace(zones_[index], visible=bool(on))))

    def set_footprint_only(self, index, on):
        zones_ = self._settings().zones
        if 0 <= index < len(zones_):
            self._apply(lambda: self._store.set_zone(index, replace(zones_[index], footprint_only=bool(on))))

    def _set_draw_mode(self, on):
        if self._map is not None:
            self._map.set_draw_mode(on)
        if on:
            self._report(f"Drag on the map to draw a {self._kind_combo.currentText()} zone.")

    def _on_map_drawn(self, x_min, x_max, y_min, y_max):
        self._draw_btn.setChecked(False)
        kind = self._kind_combo.currentData()
        if self._apply(lambda: self._store.add_zone(zones.new_zone(
                self._settings(), kind, x_min, y_min, x_max, y_max, limits=self._store.limits))):
            self.select(len(self._settings().zones) - 1)

    def _add_default(self):
        kind = self._kind_combo.currentData()
        if self._apply(lambda: self._store.add_zone(
                zones.new_zone(self._settings(), kind, limits=self._store.limits))):
            self.select(len(self._settings().zones) - 1)

    def _on_map_edited(self, index, x_min, x_max, y_min, y_max):
        zone = self._settings().zones[index]
        self._selected = index
        self._apply(lambda: self._store.set_zone(
            index, replace(zone, x_min=x_min, x_max=x_max, y_min=y_min, y_max=y_max)))

    def _delete(self):
        zone = self._zone()
        if zone is None:
            return
        if ask_confirm(self, "Delete zone", f"Delete the {zone.name} zone? It no longer protects "
                       "that area.", confirm="Delete", cancel="Keep", destructive=True):
            self._apply(lambda: self._store.remove_zone(self._selected))

    # -- editing --------------------------------------------------------

    def _edit_value(self, key):
        settings = self._settings()
        if key == "clearance":
            value = ask_text(self, "Clearance", "Clearance (mm), kept from every zone:",
                             f"{settings.clearance:g}", validator=_parse_mm)
            if value is not None:
                self._apply(lambda: self._store.update(clearance=value))
            return
        zone = self._zone()
        if zone is None:
            return
        if key == "name":
            value = ask_text(self, "Zone name", "Name:", zone.name, validator=lambda t: t.strip())
            if value is not None:
                self._change_zone(name=value)
            return
        labels = {"x_min": "X from", "x_max": "X to", "y_min": "Y from", "y_max": "Y to",
                  "z_top": "Top Z (machine, tool tip)",
                  "vise_opening": "Opening between the jaws (0 = closed)",
                  "vise_jaw_width": "Jaw width", "vise_jaw_height": "Jaw height",
                  "vise_height": "Vise height (foot to jaw top)",
                  "vise_stock_width": "Stock width across the jaws (0 = jaw width)",
                  "vise_stock_height": "Stock height (it sits on the parallels or the jaw floor)",
                  "vise_parallel_height": "Parallel height (lower than the jaws)"}
        if key == "vise_jaw_width":
            value = ask_text(self, zone.name, "Jaw width (mm), the vise zone's width:",
                             f"{zones.vise_jaw_width(zone):g}", validator=_parse_mm)
            if value is not None:
                self._apply(lambda: self._store.set_zone(self._selected,
                                                         zones.vise_with_jaw_width(zone, value)))
            return
        current = getattr(zone, key)
        value = ask_text(self, zone.name, f"{labels[key]} (mm):",
                         "" if current is None else f"{current:g}", validator=_parse_mm)
        if value is not None:
            self._change_zone(**{key: value})

    def _set_kind(self, _index):
        kind = self._type_combo.currentData()
        zone = self._zone()
        if zone is not None and kind != zone.kind:
            # A vise starts on the table (zones.on_table gives its Top Z).
            self._change_zone(kind=kind, **({"vise_on_table": True} if kind == "vise" else {}))

    def _set_full_height(self, on):
        zone = self._zone()
        if zone is None:
            return
        if on:
            self._change_zone(z_top=None)
        elif zone.z_top is None:
            # Start from the tool tip's height when known.
            tip = self._guard.tip() if self._guard is not None else None
            start = tip[2] if tip is not None else 0.0
            self._change_zone(z_top=round(start, 3))

    def _tip_or_warn(self):
        tip = self._guard.tip() if self._guard is not None else None
        if tip is None:
            self._report("The machine position is not known yet.", error=True)
        return tip

    def _teach_corner(self, which):
        zone, tip = self._zone(), self._tip_or_warn()
        if zone is None or tip is None:
            return
        x, y = round(tip[0], 3), round(tip[1], 3)
        # The taught corner moves; the opposite corner stays.
        other = (zone.x_max, zone.y_max) if which == 1 else (zone.x_min, zone.y_min)
        self._change_zone(x_min=min(x, other[0]), x_max=max(x, other[0]),
                          y_min=min(y, other[1]), y_max=max(y, other[1]))

    def _teach_top(self):
        if self._zone() is not None and (tip := self._tip_or_warn()) is not None:
            self._change_zone(z_top=round(tip[2], 3))

    def _fit(self):
        zone = self._zone()
        if zone is None:
            return
        if zone.kind == "atc" and self._atc is not None:
            self._apply(lambda: self._store.set_zone(self._selected, zones.fit_atc(zone, self._atc.settings)))
        elif zone.kind == "tls" and self._tls is not None:
            self._apply(lambda: self._store.set_zone(self._selected, zones.fit_tls(zone, self._tls.settings)))

    def _set_model(self, _index):
        value = self._model_combo.currentData()
        if value is not None:
            self._change_zone(model=value)

    def _load_model(self):
        zone = self._zone()
        folder = self._store.models_dir if self._store is not None else None
        if zone is None or folder is None:
            return
        path = FileBrowserDialog.get_open_path(
            self, folder, title="Load 3D Model", extensions=zones.IMPORT_EXTENSIONS,
            confirm="Load", root_label="Zone Models", new_files=False,
        )
        if path is None:
            return
        if path.suffix.lower() in zones.STEP_EXTENSIONS:
            self._convert_step(path, folder, zone.name)
            return
        try:
            # Copied into zone_models (from a USB stick, say): the zones
            # file keeps the name only, never a path outside that folder.
            name = zones.import_model(path, folder)
        except (OSError, ValueError) as exc:
            self._report(str(exc), error=True)
            return
        self._change_zone(model=name)

    def _convert_step(self, path, folder, zone_name):
        """Convert the STEP part to an STL in zone_models off the UI thread
        (a big part takes seconds, and jogs must keep answering), then give
        it to the zone - found again by name: the list may change meanwhile."""
        self._load_btn.setEnabled(False)
        try:
            big = path.stat().st_size > _BIG_STEP_BYTES
        except OSError:
            big = False
        self._report(
            f"Converting {path.name}… This big file can take minutes: an STL exported from "
            "your CAD loads at once." if big else f"Converting {path.name}…"
        )
        job = _StepJob()
        job.done.connect(self._on_step_converted)
        self._step_job = job   # keeps the signal's sender alive

        def work():
            try:
                model, warnings = zones.convert_step_model(path, folder)
                job.finish(zone_name, model, " ".join(warnings))
            except (OSError, ValueError) as exc:
                job.finish(zone_name, "", str(exc))

        threading.Thread(target=work, name="zone-step", daemon=True).start()

    def _on_step_converted(self, zone_name, model, note):
        self._load_btn.setEnabled(True)
        self._step_job = None
        if not model:
            self._report(note, error=True)
            return
        names = [z.name for z in self._settings().zones]
        if zone_name not in names:
            self._report(f"{model} is ready in Zone Models; the {zone_name} zone is gone.")
            return
        index = names.index(zone_name)
        zone = self._settings().zones[index]
        if self._apply(lambda: self._store.set_zone(index, replace(zone, model=model))):
            self._report(f"{model} is shown on the {zone_name} zone. {note}".strip())

    def sizeHint(self):
        return QSize(820, 900)

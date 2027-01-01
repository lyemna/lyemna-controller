# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Design section (sidebar): the part designer's panel in the right
column - the plate, the features list, the selected feature's values,
undo/redo, open and save, and Send to ncCam. The drawing is
design_canvas.py, in the left column. Spec: docs/dev/part-designer.md.

Every change goes through _commit: the edited design is checked like a
file (design.from_dict), so the panel can never hold an invalid design; a
refused value shows why and the field goes back.
"""

import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..nccam import design as d
from ..theme import (
    ACCENT,
    ACCENT_TEXT,
    BORDER,
    BUTTON_BG,
    BUTTON_STYLE,
    COMBO_STYLE,
    DISABLED_TEXT,
    NCCAM_FEATURE_COLORS,
    PANEL_BG,
    PLAY_BUTTON_STYLE,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
)
from .message_dialog import show_error

KIND_NAMES = {"outline": "Outline", "pocket": "Pocket", "through": "Through cut",
              "hole": "Hole", "island": "Island"}
SHAPE_NAMES = {"rect": "Rectangle", "circle": "Circle", "slot": "Slot",
               "polygon": "Polygon", "polyline": "Polyline"}
# Each shape's fields on the panel: (key, label, decimals or "int").
_SHAPE_FORM = {
    "rect": (("cx", "Centre X", 3), ("cy", "Centre Y", 3), ("width", "Width", 3),
             ("depth", "Depth", 3), ("radius", "Corner radius", 3), ("angle", "Angle °", 2)),
    "circle": (("cx", "Centre X", 3), ("cy", "Centre Y", 3), ("diameter", "Diameter", 3)),
    "slot": (("x1", "End 1 X", 3), ("y1", "End 1 Y", 3), ("x2", "End 2 X", 3),
             ("y2", "End 2 Y", 3), ("width", "Width", 3)),
    "polygon": (("cx", "Centre X", 3), ("cy", "Centre Y", 3), ("sides", "Sides", "int"),
                ("size", "Size (across corners)", 3), ("angle", "Angle °", 2)),
}
_UNDO_LIMIT = 100

_SECTION = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;"
_CARD = (
    "QFrame#card {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 6px;"
    "}"
)
_FIELD = (
    "QDoubleSpinBox, QSpinBox, QLineEdit {"
    f"background-color: {BUTTON_BG}; color: {TEXT_STRONG}; border: 1px solid {BORDER}; "
    "border-radius: 4px; padding: 3px 6px; font-size: 13px;"
    "}"
)
_LIST = (
    "QListWidget {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
    "border-radius: 4px; outline: none; font-size: 13px;"
    "}"
    f"QListWidget::item {{ padding: 6px; border-bottom: 1px solid {BORDER}; }}"
    f"QListWidget::item:selected {{ background-color: {ACCENT}; color: {ACCENT_TEXT}; }}"
)


def _label(text, style=None, wrap=False):
    label = QLabel(text)
    label.setStyleSheet(style or f"color: {TEXT_COLOR};")
    label.setWordWrap(wrap)
    return label


def _button(text, slot, style=BUTTON_STYLE + WIDE_BUTTON_PADDING, height=36):
    button = QPushButton(text)
    button.setStyleSheet(style)
    button.setMinimumHeight(height)
    button.clicked.connect(slot)
    return button


def _card():
    frame = QFrame()
    frame.setObjectName("card")
    frame.setStyleSheet(_CARD)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(10, 8, 10, 10)
    layout.setSpacing(6)
    return frame, layout


def _number_box(value, low, high, decimals=3, integer=False):
    box = QSpinBox() if integer else QDoubleSpinBox()
    box.setRange(int(low) if integer else low, int(high) if integer else high)
    if not integer:
        box.setDecimals(decimals)
    box.setValue(int(value) if integer else value)
    box.setButtonSymbols(QDoubleSpinBox.NoButtons)
    box.setKeyboardTracking(False)
    box.setStyleSheet(_FIELD)
    box.setMinimumHeight(32)
    return box


def describe_feature(f):
    k = f.shape.params
    if f.shape.kind == "rect":
        size = f"{k['width']:g} × {k['depth']:g}"
    elif f.shape.kind == "circle":
        size = f"Ø{k['diameter']:g}"
    elif f.shape.kind == "slot":
        size = f"slot {k['width']:g}"
    elif f.shape.kind == "polygon":
        size = f"{k['sides']}-sided {k['size']:g}"
    else:
        size = f"{len(k['points'])} points"
    parts = [KIND_NAMES[f.kind], size]
    if f.kind in ("pocket", "island") or (f.kind == "hole" and not f.through):
        parts.append(f"{f.depth:g} mm")
    if f.kind == "hole" and f.through:
        parts.append("through")
    if f.pattern is not None and f.pattern.count > 1:
        parts.append(f"× {f.pattern.count}")
    if f.mirror_x or f.mirror_y:
        parts.append("mirrored")
    name = f"{f.name} · " if f.name else ""
    return name + " · ".join(parts) + ("  (hidden)" if f.hidden else "")


class DesignPanel(QWidget):
    sendRequested = Signal(object)          # a checked design.Design
    # The operator changed the design (an edit, Undo or Redo): the project
    # it belongs to has unsaved changes (ProjectController).
    edited = Signal()
    # The page shown changed (2D values or a plugin's panel): the width
    # it needs changed (main window's slider).
    pageSwitched = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._canvas = None
        self._design = d.Design()
        self._selected = -1
        self._undo, self._redo = [], []
        self._placing = None                # what the next canvas taps set
        # The design and Undo depth when placing started: Esc goes back.
        self._placing_from = None
        self._loading = False
        self._feed = None                   # DesignFeed (set_feed)

        # The designer's values (2D), or a plugin's panel while its 3D view
        # is shown (Plugin.create_design_panel, show_panel).
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        outer.addWidget(self._pages)
        self._content = QWidget()
        # Esc cancels the drawing in progress. On the 2D values, so it is
        # only active in 2D (a plugin's 3D view has its own Esc).
        self._escape = QShortcut(QKeySequence(Qt.Key_Escape), self._content)
        self._escape.setContext(Qt.WindowShortcut)
        self._escape.activated.connect(self.cancel_placing)
        self._pages.addWidget(self._content)
        self._panels = []
        # Only the page shown sets the width it needs: a narrow plugin
        # panel lets the column slide narrower than the 2D values allow.
        self._pages.currentChanged.connect(self._size_to_current)

        root = QVBoxLayout(self._content)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(_label("Design a Part", f"color: {TEXT_STRONG}; font-size: 16px; font-weight: 700;"))
        self._name = QLineEdit(self._design.name)
        self._name.setStyleSheet(_FIELD)
        self._name.setMinimumHeight(32)
        self._name.editingFinished.connect(self._rename)
        head.addWidget(self._name, stretch=1)
        # New, Open, Save, Undo and Redo are in the top bar (ProjectBar).
        root.addLayout(head)

        # 2D | 3D: shown while a plugin gives the Design section a 3D view
        # (set_3d_available); 3D switches to the plugin's view and panel.
        self._modes = QWidget()
        modes = QHBoxLayout(self._modes)
        modes.setContentsMargins(0, 0, 0, 0)
        modes.setSpacing(0)
        self._mode_buttons = {}
        for text, radius in (("2D", "border-top-left-radius: 4px; border-bottom-left-radius: 4px;"),
                             ("3D", "border-top-right-radius: 4px; border-bottom-right-radius: 4px;")):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setFixedSize(64, 32)
            button.setStyleSheet(TOGGLE_STYLE + f"QPushButton {{ border-radius: 1px; {radius} }}")
            button.clicked.connect(self._on_mode_clicked)
            modes.addWidget(button)
            self._mode_buttons[text] = button
        self._mode_buttons["2D"].setChecked(True)
        modes.addStretch(1)
        self._modes.hide()
        root.addWidget(self._modes)

        card, layout = _card()
        layout.addWidget(_label("PLATE", _SECTION))
        row = QHBoxLayout()
        self._plate_boxes = {}
        for key, label in (("width", "Width X"), ("depth", "Depth Y"), ("thickness", "Thickness Z")):
            row.addWidget(_label(label, f"color: {TEXT_MUTED};"))
            box = _number_box(getattr(self._design.plate, key), d.MIN_SIZE, d.MAX_SIZE, 2)
            box.setSuffix(" mm")
            box.valueChanged.connect(lambda v, k=key: self._set_plate(k, v))
            row.addWidget(box, stretch=1)
            self._plate_boxes[key] = box
        layout.addLayout(row)
        root.addWidget(card)

        card, layout = _card()
        layout.addWidget(_label("ADD", _SECTION))
        row = QHBoxLayout()
        self._shape_combo = QComboBox()
        self._shape_combo.setStyleSheet(COMBO_STYLE)
        self._shape_combo.setMinimumHeight(36)
        for key, name in SHAPE_NAMES.items():
            self._shape_combo.addItem(name, key)
        row.addWidget(self._shape_combo)
        for kind in ("pocket", "through", "hole", "island", "outline"):
            button = _button(f"+ {KIND_NAMES[kind]}", lambda _c=False, k=kind: self._add(k))
            row.addWidget(button)
        layout.addLayout(row)
        root.addWidget(card)

        card, layout = _card()
        layout.addWidget(_label("FEATURES (cut in this order)", _SECTION))
        self._list = QListWidget()
        self._list.setStyleSheet(_LIST)
        self._list.setMinimumHeight(150)
        self._list.currentRowChanged.connect(self._select)
        layout.addWidget(self._list)
        row = QHBoxLayout()
        for text, slot in (("Up", lambda: self._move(-1)), ("Down", lambda: self._move(1)),
                           ("Duplicate", self._duplicate), ("Hide / Show", self._toggle_hidden)):
            row.addWidget(_button(text, slot))
        row.addStretch(1)
        row.addWidget(_button("Delete", self._delete, STOP_BUTTON_STYLE + WIDE_BUTTON_PADDING))
        layout.addLayout(row)
        root.addWidget(card)

        self._editor_card, self._editor = _card()
        root.addWidget(self._editor_card)

        self._message = _label("", f"color: {STATUS_HIGH};", wrap=True)
        root.addWidget(self._message)
        root.addStretch(1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(_button("Send to ncCam", self._send, PLAY_BUTTON_STYLE + WIDE_BUTTON_PADDING, 40))
        root.addLayout(foot)
        self._refresh()

    # -- wiring ----------------------------------------------------------

    def set_canvas(self, canvas):
        self._canvas = canvas
        canvas.featurePicked.connect(self._on_picked)
        canvas.pointPicked.connect(self._on_point)
        canvas.set_design(self._design, self._selected)

    def design(self):
        return self._design

    # -- plugins: 2D | 3D and a panel for the 3D view ---------------------

    def set_3d_available(self, available):
        """A plugin gives the Design section a 3D view: Design is then 3D
        (main window), with no 2D | 3D switch; without one, the 2D
        designer as before."""
        self._modes.setVisible(False)

    def _on_mode_clicked(self):
        # The switch itself stays on 2D: 3D shows the plugin's panel instead
        # of this one, which has its own 2D | 3D (3D checked) to come back.
        self._mode_buttons["2D"].setChecked(True)
        if self.sender() is self._mode_buttons["3D"] and self._feed is not None:
            self._feed.request_view(True)

    def add_panel(self, widget):
        """A plugin's panel (Plugin.create_design_panel), shown instead of
        the designer's values while its 3D view is shown."""
        self._panels.append(widget)
        self._pages.addWidget(widget)

    def remove_panel(self, widget):
        if widget in self._panels:
            if self._pages.currentWidget() is widget:
                self._pages.setCurrentWidget(self._content)
            self._panels.remove(widget)
            self._pages.removeWidget(widget)

    def show_panel(self, show):
        """3D: the first plugin panel; 2D: the designer's values."""
        panel = self._panels[0] if (show and self._panels) else self._content
        self._pages.setCurrentWidget(panel)

    def panel_shown(self):
        return self._pages.currentWidget() is not self._content

    def current_min_width(self):
        """The width the page shown needs (the main window's slider)."""
        return self._pages.currentWidget().minimumSizeHint().width()

    def _size_to_current(self, _index):
        current = self._pages.currentWidget()
        for i in range(self._pages.count()):
            page = self._pages.widget(i)
            policy = QSizePolicy.Preferred if page is current else QSizePolicy.Ignored
            page.setSizePolicy(policy, policy)
        self._pages.updateGeometry()
        self.pageSwitched.emit(_index)

    def set_feed(self, feed):
        """Publish every change to `feed` (design_feed.DesignFeed), for the
        plugins that follow the design."""
        self._feed = feed
        feed.model3dRequested.connect(self._apply_model3d)
        feed.base3dRequested.connect(self._apply_base3d)
        feed.historyRequested.connect(self._on_history_requested)
        feed.publish(d.to_dict(self._design))
        feed.set_history(bool(self._undo), bool(self._redo))

    def _on_history_requested(self, step):
        # A plugin's Undo / Redo (its 3D panel hides this page's buttons).
        if step == "undo":
            self.undo()
        elif step == "redo":
            self.redo()

    def _apply_base3d(self, base):
        if base != self._design.base3d:
            self._commit(lambda x: setattr(x, "base3d", base))

    def _apply_model3d(self, model3d):
        """A plugin's new 3D features, as one edit (Undo goes back)."""
        if model3d != self._design.model3d:
            self._commit(lambda x: setattr(x, "model3d", model3d))

    # -- changes ---------------------------------------------------------

    def _commit(self, change, select=None):
        """Apply `change` (a function editing a copy of the design), check
        the result, keep the old one for Undo. Returns True when kept."""
        candidate = self._design.copy()
        try:
            change(candidate)
            checked = d.from_dict(d.to_dict(candidate))
        except d.DesignError as exc:
            self._message.setText(str(exc))
            self._refresh()  # the fields go back to the kept values
            return False
        self._undo.append(d.to_dict(self._design))
        del self._undo[:-_UNDO_LIMIT]
        self._redo.clear()
        self._design = checked
        if select is not None:
            self._selected = select
        self._selected = min(self._selected, len(self._design.features) - 1)
        self._message.setText("")
        self._refresh()
        self.edited.emit()
        return True

    def undo(self):
        if self._undo:
            self._redo.append(d.to_dict(self._design))
            self._design = d.from_dict(self._undo.pop())
            self._selected = min(self._selected, len(self._design.features) - 1)
            self._message.setText("")
            self._refresh()
            self.edited.emit()

    def redo(self):
        if self._redo:
            self._undo.append(d.to_dict(self._design))
            self._design = d.from_dict(self._redo.pop())
            self._selected = min(self._selected, len(self._design.features) - 1)
            self._message.setText("")
            self._refresh()
            self.edited.emit()

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def _rename(self):
        name = self._name.text().strip() or "part"
        if name != self._design.name:
            self._commit(lambda x: setattr(x, "name", name))

    def _set_plate(self, key, value):
        if self._loading:
            return
        self._commit(lambda x: setattr(x.plate, key, float(value)))

    def _add(self, kind):
        shape = self._shape_combo.currentData()
        feature = d.new_feature(kind, shape, self._design.plate)
        n = len(self._design.features)
        self._commit(lambda x: x.features.append(feature), select=n)

    def _move(self, step):
        i = self._selected
        j = i + step
        if i < 0 or not 0 <= j < len(self._design.features):
            return

        def change(x):
            x.features[i], x.features[j] = x.features[j], x.features[i]

        self._commit(change, select=j)

    def _duplicate(self):
        i = self._selected
        if i >= 0:
            self._commit(lambda x: x.features.insert(i + 1, copy.deepcopy(x.features[i])), select=i + 1)

    def _toggle_hidden(self):
        i = self._selected
        if i >= 0:
            self._commit(lambda x: setattr(x.features[i], "hidden", not x.features[i].hidden))

    def _delete(self):
        i = self._selected
        if i >= 0:
            self._commit(lambda x: x.features.pop(i), select=i - 1 if i > 0 else 0)

    def _set_shape(self, key, value):
        i = self._selected
        if self._loading or i < 0:
            return
        value = int(value) if key == "sides" else float(value)
        self._commit(lambda x: x.features[i].shape.params.__setitem__(key, value))

    def _set_feature(self, attr, value):
        i = self._selected
        if self._loading or i < 0:
            return
        self._commit(lambda x: setattr(x.features[i], attr, value))

    def _set_pattern(self, key, value):
        i = self._selected
        if self._loading or i < 0:
            return

        def change(x):
            f = x.features[i]
            if key == "kind":
                if value == "none":
                    f.pattern = None
                else:
                    cx = x.plate.width / 2
                    cy = x.plate.depth / 2
                    f.pattern = d.Pattern(value, 2, 20.0, 360.0 if value == "circular" else 0.0, cx, cy)
                return
            setattr(f.pattern, key, int(value) if key == "count" else float(value))

        self._commit(change)

    def _set_point(self, row, column, value):
        i = self._selected
        if self._loading or i < 0:
            return
        self._commit(lambda x: x.features[i].shape.params["points"][row].__setitem__(column, float(value)))

    def _remove_point(self, row):
        i = self._selected
        if i >= 0:
            self._commit(lambda x: x.features[i].shape.params["points"].pop(row))

    # -- placing with the drawing ---------------------------------------

    def _start_placing(self, what):
        """Next taps on the drawing set `what`: "centre", "end1", "end2" or
        "points" (append to a polyline)."""
        if self._placing is None:
            self._placing_from = (d.to_dict(self._design), len(self._undo))
        self._placing = what
        if self._canvas is not None:
            self._canvas.set_place_mode(True)
        self._message.setText({
            "centre": "Tap the drawing to place the centre.",
            "end1": "Tap the drawing to place end 1.",
            "end2": "Tap the drawing to place end 2.",
            "points": "Tap the drawing to add points. Tap Done when finished, Esc to cancel.",
        }[what])
        self._message.setStyleSheet(f"color: {TEXT_MUTED};")
        self._refresh_editor()

    def cancel_placing(self):
        """Esc: stop placing, and take back the points it added (a polyline's
        new points), as if it hadn't started."""
        if self._placing is None:
            return
        start, depth = self._placing_from or (None, len(self._undo))
        if start is not None and d.to_dict(self._design) != start:
            self._design = d.from_dict(start)
            del self._undo[depth:]
            self._redo.clear()
            self._selected = min(self._selected, len(self._design.features) - 1)
        self._stop_placing()
        self._message.setText("Drawing cancelled.")
        self._message.setStyleSheet(f"color: {TEXT_MUTED};")

    def _stop_placing(self):
        self._placing = None
        self._placing_from = None
        if self._canvas is not None:
            self._canvas.set_place_mode(False)
        self._message.setText("")
        self._message.setStyleSheet(f"color: {STATUS_HIGH};")
        self._refresh_editor()

    def _on_point(self, x, y):
        i = self._selected
        what = self._placing
        if i < 0 or what is None:
            return
        if what == "points":
            self._commit(lambda d_: d_.features[i].shape.params["points"].append([x, y, 0.0]))
            if self._placing == "points":  # keep adding
                self._canvas.set_place_mode(True)
            return
        keys = {"centre": ("cx", "cy"), "end1": ("x1", "y1"), "end2": ("x2", "y2")}[what]

        def change(d_):
            d_.features[i].shape.params[keys[0]] = x
            d_.features[i].shape.params[keys[1]] = y

        self._stop_placing()
        self._commit(change)

    def _on_picked(self, index):
        if self._placing is None and index != self._selected:
            self._list.setCurrentRow(index)

    def _select(self, row):
        if self._loading:
            return
        if self._placing is not None:
            self._stop_placing()
        self._selected = row
        self._refresh_editor()
        if self._canvas is not None:
            self._canvas.set_design(self._design, self._selected)

    # -- showing ---------------------------------------------------------

    def _refresh(self):
        self._loading = True
        try:
            self._name.setText(self._design.name)
            for key, box in self._plate_boxes.items():
                box.setValue(getattr(self._design.plate, key))
            self._list.clear()
            for i, f in enumerate(self._design.features):
                item = QListWidgetItem(f"{i + 1}. {describe_feature(f)}")
                item.setForeground(QColor(NCCAM_FEATURE_COLORS.get(f.kind, TEXT_COLOR)))
                self._list.addItem(item)
            self._list.setCurrentRow(self._selected)
        finally:
            self._loading = False
        self._refresh_editor()
        if self._canvas is not None:
            self._canvas.set_design(self._design, self._selected)
        if self._feed is not None:
            self._feed.publish(d.to_dict(self._design))
            self._feed.set_history(bool(self._undo), bool(self._redo))

    def _refresh_editor(self):
        layout = self._editor
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                _clear_layout(item.layout())
        i = self._selected
        if i < 0 or i >= len(self._design.features):
            self._editor_card.setVisible(bool(self._design.features))
            layout.addWidget(_label("Tap a feature in the list or on the drawing to edit it.",
                                    f"color: {DISABLED_TEXT};"))
            return
        self._editor_card.setVisible(True)
        f = self._design.features[i]
        self._loading = True
        try:
            title = QHBoxLayout()
            title.addWidget(_label(f"{KIND_NAMES[f.kind].upper()} · {SHAPE_NAMES[f.shape.kind].upper()}", _SECTION))
            title.addStretch(1)
            name = QLineEdit(f.name)
            name.setPlaceholderText("Name (optional)")
            name.setStyleSheet(_FIELD)
            name.setMinimumHeight(32)
            name.editingFinished.connect(lambda: self._set_feature("name", name.text().strip()))
            title.addWidget(name)
            layout.addLayout(title)
            self._shape_fields(f, layout)
            self._operation_fields(f, layout)
            self._copy_fields(f, layout)
        finally:
            self._loading = False

    def _grid_row(self, layout, items):
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        for n, (label, widget) in enumerate(items):
            grid.addWidget(_label(label, f"color: {TEXT_MUTED}; font-size: 12px;"), (n // 3) * 2, n % 3)
            grid.addWidget(widget, (n // 3) * 2 + 1, n % 3)
        layout.addLayout(grid)

    def _shape_fields(self, f, layout):
        k = f.shape.params
        if f.shape.kind == "polyline":
            for row, point in enumerate(k["points"]):
                line = QHBoxLayout()
                line.addWidget(_label(f"{row + 1}", f"color: {TEXT_MUTED};"))
                for col, (label, low, high) in enumerate((("X", -d.MAX_SIZE, d.MAX_SIZE),
                                                          ("Y", -d.MAX_SIZE, d.MAX_SIZE),
                                                          ("Arc", -10.0, 10.0))):
                    box = _number_box(point[col], low, high, 3)
                    box.setPrefix(f"{label} ")
                    box.valueChanged.connect(lambda v, r=row, c=col: self._set_point(r, c, v))
                    line.addWidget(box, stretch=1)
                remove = _button("✕", lambda _c=False, r=row: self._remove_point(r))
                remove.setFixedWidth(40)
                line.addWidget(remove)
                layout.addLayout(line)
            layout.addWidget(_label("Arc: 0 = straight to the next point; 1 = a half circle to the left, "
                                    "-1 to the right.", f"color: {DISABLED_TEXT}; font-size: 11px;", wrap=True))
            row = QHBoxLayout()
            if self._placing == "points":
                row.addWidget(_button("Done", self._stop_placing, PLAY_BUTTON_STYLE + WIDE_BUTTON_PADDING))
            else:
                row.addWidget(_button("Add points on the drawing", lambda: self._start_placing("points")))
            row.addStretch(1)
            layout.addLayout(row)
            return
        items = []
        for key, label, decimals in _SHAPE_FORM[f.shape.kind]:
            integer = decimals == "int"
            low, high = (3, 64) if integer else (-d.MAX_SIZE, d.MAX_SIZE)
            box = _number_box(k[key], low, high, 3 if integer else decimals, integer)
            if not integer and key not in ("angle",):
                box.setSuffix(" mm")
            box.valueChanged.connect(lambda v, key=key: self._set_shape(key, v))
            items.append((label, box))
        self._grid_row(layout, items)
        row = QHBoxLayout()
        if f.shape.kind == "slot":
            row.addWidget(_button("Place end 1", lambda: self._start_placing("end1")))
            row.addWidget(_button("Place end 2", lambda: self._start_placing("end2")))
        else:
            row.addWidget(_button("Place centre on the drawing", lambda: self._start_placing("centre")))
        row.addStretch(1)
        layout.addLayout(row)

    def _operation_fields(self, f, layout):
        if f.kind == "hole":
            row = QHBoxLayout()
            through = QPushButton("Through")
            through.setCheckable(True)
            through.setChecked(f.through)
            through.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
            through.setMinimumHeight(34)
            through.toggled.connect(lambda on: self._set_feature("through", on))
            row.addWidget(through)
            if not f.through:
                row.addWidget(_label("Depth", f"color: {TEXT_MUTED};"))
                box = _number_box(f.depth, d.MIN_SIZE, self._design.plate.thickness, 3)
                box.setSuffix(" mm")
                box.valueChanged.connect(lambda v: self._set_feature("depth", float(v)))
                row.addWidget(box)
            row.addStretch(1)
            layout.addLayout(row)
        elif f.kind in ("pocket", "island"):
            row = QHBoxLayout()
            label = "Depth below the top" if f.kind == "pocket" else "Top, below the plate's top (0 = flush)"
            row.addWidget(_label(label, f"color: {TEXT_MUTED};"))
            low = d.MIN_SIZE if f.kind == "pocket" else 0.0
            box = _number_box(f.depth, low, self._design.plate.thickness, 3)
            box.setSuffix(" mm")
            box.valueChanged.connect(lambda v: self._set_feature("depth", float(v)))
            row.addWidget(box)
            row.addStretch(1)
            layout.addLayout(row)

    def _copy_fields(self, f, layout):
        row = QHBoxLayout()
        row.addWidget(_label("Pattern", f"color: {TEXT_MUTED};"))
        combo = QComboBox()
        combo.setStyleSheet(COMBO_STYLE)
        combo.setMinimumHeight(34)
        for key, text in (("none", "None"), ("linear", "Linear"), ("circular", "Circular")):
            combo.addItem(text, key)
        combo.setCurrentIndex({"none": 0, "linear": 1, "circular": 2}[f.pattern.kind if f.pattern else "none"])
        combo.currentIndexChanged.connect(lambda _i: self._set_pattern("kind", combo.currentData()))
        row.addWidget(combo)
        row.addStretch(1)
        for attr, text in (("mirror_x", "Mirror left-right"), ("mirror_y", "Mirror front-back")):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setChecked(getattr(f, attr))
            button.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
            button.setMinimumHeight(34)
            button.toggled.connect(lambda on, a=attr: self._set_feature(a, on))
            row.addWidget(button)
        layout.addLayout(row)
        p = f.pattern
        if p is None:
            return
        count = _number_box(p.count, 1, d.MAX_COPIES, integer=True)
        count.valueChanged.connect(lambda v: self._set_pattern("count", v))
        items = [("Copies", count)]
        if p.kind == "linear":
            fields = (("spacing", "Spacing", " mm"), ("angle", "Direction °", ""))
        else:
            fields = (("angle", "Total angle °", ""), ("cx", "Centre X", " mm"), ("cy", "Centre Y", " mm"))
        for key, label, suffix in fields:
            box = _number_box(getattr(p, key), -d.MAX_SIZE if key != "angle" else -360.0,
                              d.MAX_SIZE if key != "angle" else 360.0, 3)
            box.setSuffix(suffix)
            box.valueChanged.connect(lambda v, k=key: self._set_pattern(k, v))
            items.append((label, box))
        self._grid_row(layout, items)

    # -- files and sending ----------------------------------------------

    def set_design(self, design):
        """Show `design` with an empty history (a project just opened)."""
        if self._placing is not None:
            self._stop_placing()
        self._design = design
        self._selected = -1
        self._undo.clear()
        self._redo.clear()
        self._message.setText("")
        self._refresh()
        if self._canvas is not None:
            self._canvas.fit()

    def state(self):
        """What this page holds for the project shown: the design, Undo /
        Redo and the selection, as plain data (ProjectSession keeps it
        while another project's tab shows, or the UI is rebuilt)."""
        if self._placing is not None:
            self._stop_placing()
        return {"design": d.to_dict(self._design), "undo": list(self._undo), "redo": list(self._redo),
                "selected": self._selected}

    def set_state(self, state):
        """Back to a `state` from state() (the design checked again)."""
        if self._placing is not None:
            self._stop_placing()
        self._design = d.from_dict(state["design"])
        self._undo[:] = list(state.get("undo", ()))[-_UNDO_LIMIT:]
        self._redo[:] = list(state.get("redo", ()))[-_UNDO_LIMIT:]
        self._selected = min(int(state.get("selected", -1)), len(self._design.features) - 1)
        self._message.setText("")
        self._refresh()
        if self._canvas is not None:
            self._canvas.fit()

    def show_message(self, text, ok=True):
        self._message.setStyleSheet(f"color: {TEXT_MUTED if ok else STATUS_HIGH};")
        self._message.setText(text)

    def _send(self):
        if self._placing is not None:
            self._stop_placing()
        if self._design.model3d:
            # ncCam would plan the 2D features only and cut another part than
            # the one shown in 3D: refuse, and say how to get it there.
            show_error(self, "Send to ncCam",
                       f"This part has {len(self._design.model3d)} 3D feature(s), which Send to ncCam "
                       "can't cut. Use File › Export STEP… (top bar) and open the STEP "
                       "file in ncCam instead.")
            return
        self.sendRequested.emit(self._design.copy())



def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())

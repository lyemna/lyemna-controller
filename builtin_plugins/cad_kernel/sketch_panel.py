# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The floating panel in the 3D view's top-right corner (as CAD programs
show the sketch's options over the model):

- sketching: "SketchN", what it holds, FEATURE OPTIONS (the rectangle's
  mode, normal or construction lines; with Constraint, its twelve kinds
  as icon buttons and what to tap next), what shows (dimensions,
  constraints, points), Size new shapes (a shape just drawn asks for
  its sizes in the value box, one after another),
  Snap and its grid, Construction mode (X), the last shape's typed
  values, then Finish Sketch, Cancel and Look At;
- picking a plane (New Sketch): XY / XZ / YZ buttons, or a tap on an
  origin plane or a flat face; Offset moves the plane along its normal;
  Cancel;
- Extrude (the toolbar's Extrude, or an extrude double tapped in the
  Browser): Name, Direction, Extent Type (Distance / Distance 2, To
  Object: a face tapped in the view, All), Operation (New Body, Join,
  Cut, Intersect), Reverse Direction, Body Name (New Body), then Edit
  Sketch and Delete (editing), Cancel and OK (extrude_tool.ExtrudeTool);
- Fillet / Chamfer (the toolbar, or one double tapped in the Browser):
  no selection mode (hover shows, a tap picks), Clear and
  the picked edges listed (each with a remove button), Radius / Distance
  with its OK beside it (Enter too), Delete (editing) and Cancel
  (edge_tool.EdgeTool); the sketch's Fillet / Chamfer the same way with
  corners (no mode: picked by hover, tap and box; _fill_corners);
- a dimension being added (once placed) or changed (a double tap on
  it): its value in a small box next to it in the 3D view (DimensionPopup:
  the value, and its axis for a distance; Enter applies, Esc cancels,
  Backspace in the view deletes), which follows the view as it pans and
  zooms. The panel names it on top, with Delete / Cancel / OK for touch.

A feature's values are previewed in the 3D view as they change
(plugin.set_draft); OK saves them, Cancel puts the saved part back.
- Select with several shapes (a box dragged on empty space): how many,
  Delete, and Normal | Construction for them all;
- selecting (no tool): what is selected (a point, an edge, a face, an
  origin plane) and, on a flat face or a plane, New Sketch Here.

Hidden when there is nothing to show. The ^ button folds it to its title.
Taller than the 3D view allows, its body scrolls (set_max_height, from
the view). The right column keeps the Browser and the part's figures.
"""

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QPainterPath, QRegion
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cnc_ui import design_view_config
from cnc_ui.theme import (
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_STYLE,
    CAD_DIMENSION_COLORS,
    CAD_SIDE_ONE_COLOR,
    CAD_SIDE_TWO_COLOR,
    CHECKBOX_STYLE,
    COMBO_STYLE,
    PANEL_BG,
    PLAY_BUTTON_STYLE,
    START_LINE_ORANGE,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
)

from . import constraints as cs
from . import sketch as sk
from .look import apply_look, look_colors, restyle  # noqa: F401  (restyle: tests)
from .ribbon import _FIELDS, _TOOL, _entity_values, _icon, _spin

WIDTH = 280
_FIELD_MIN_WIDTH = 90
_FRAME = (
    "QFrame#viewPanel {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 8px;"
    "}"
)
_SECTION = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;"
_RECT_MODES = (("corner", "2-point rectangle", "rect_corner"), ("centre", "Centre rectangle", "rect_centre"),
               ("3point", "3-point rectangle", "rect_3point"))
_LINE_MODES = (("line", "Line", "line_line"), ("midpoint", "Midpoint line", "line_midpoint"))
_CIRCLE_MODES = (("centre", "Centre diameter circle", "circle_centre"), ("2point", "2-point circle", "circle_2point"),
                 ("3point", "3-point circle", "circle_3point"))
_XLINE_MODES = (("2point", "Through two points", "xline_2point"), ("horizontal", "Horizontal", "xline_horizontal"),
                ("vertical", "Vertical", "xline_vertical"), ("parallel", "Parallel", "xline_parallel"),
                ("perpendicular", "Perpendicular", "xline_perpendicular"))
_ARC_MODES = (("3point", "3-point arc", "arc_3point"), ("centre", "Centre point arc", "arc_centre"),
              ("tangent", "Tangent arc", "arc_tangent"))
_LINE_TYPES = ((False, "Normal"), (True, "Construction"))
_TOOL_NAMES = {"select": "Select", "line": "Line", "rectangle": "Rectangle", "circle": "Circle", "arc": "Arc", "spline": "Spline", "xline": "X-Line", "project": "Project", "trim": "Trim", "offset": "Offset",
               "sketch_fillet": "Fillet", "sketch_chamfer": "Chamfer", "mirror": "Mirror", "circular": "Circular Pattern",
               "rectangular": "Rectangular Pattern",
               "dimension": "Dimension", "constraint": "Constraint"}
_KIND_COLUMNS = 3
# Extrude's choices, as CAD programs name them.
_DIRECTIONS = (("one", "One Side"), ("two", "Two Sides"), ("symmetric", "Symmetric"))
_EXTENTS = (("distance", "Distance"), ("to", "To Object"), ("all", "All"))
_OPERATIONS = (("new", "New Body"), ("join", "Join"), ("cut", "Cut"), ("intersect", "Intersect"))
_LINE_FIELD = (
    f"QLineEdit {{ background-color: {BUTTON_BG}; color: {TEXT_STRONG}; border: 1px solid {BORDER};"
    " border-radius: 4px; padding: 3px 6px; font-size: 13px; }"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)
# The picked corners / edges list: rows this tall, the list's room for
# about five of them before it scrolls; each row's ✕ small (it sits in a
# list the operator opened on purpose, and the rows stay short).
_PICK_ROW_HEIGHT = 28
_PICK_LIST_ROWS = 5
_PICK_DROP_SIZE = 24
_PICK_HEAD = (
    "QPushButton { background: transparent; border: none; text-align: left;"
    f" color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px; padding: 0; }}"
    f"QPushButton:hover {{ color: {TEXT_STRONG}; }}"
)
_PICK_DROP = BUTTON_STYLE + " QPushButton { font-size: 11px; padding: 0; }"
_OP_TOOLS = ("offset", "sketch_fillet", "sketch_chamfer", "mirror", "circular", "rectangular")
_POPUP = (
    # The open list: a border, and the item under the finger or the mouse
    # and the current one in colours that show (the default style's hover
    # didn't, on the dark panel). Items tall enough to tap.
    f"QAbstractItemView {{ background-color: {PANEL_BG}; color: {TEXT_COLOR}; border: 1px solid {ACCENT};"
    " border-radius: 4px; outline: 0; padding: 2px; }"
    "QAbstractItemView::item { min-height: 30px; padding: 0 8px; border-radius: 3px; }"
    f"QAbstractItemView::item:hover {{ background-color: {BUTTON_HOVER}; color: {TEXT_STRONG}; }}"
    f"QAbstractItemView::item:selected {{ background-color: {ACCENT}; color: {TEXT_STRONG}; }}"
)


def _side_label(text, sides):
    """A distance's label with a dot per side it sets (1: CAD_SIDE_ONE_COLOR,
    2: CAD_SIDE_TWO_COLOR), as its block is coloured in the 3D view."""
    if not sides:
        return text
    colors = {1: CAD_SIDE_ONE_COLOR, 2: CAD_SIDE_TWO_COLOR}
    dots = "".join(f'<span style="color: {colors[s]}; font-size: 14px;">●</span>' for s in sides)
    return f"<span>{dots}&nbsp;{text}</span>"


def _combo_style(combo):
    """A drop-down in the panel's style, its open list readable."""
    combo.setStyleSheet(COMBO_STYLE)
    # ::item rules apply only with a styled delegate.
    combo.setItemDelegate(QStyledItemDelegate(combo))
    combo.view().setStyleSheet(_POPUP)


def _label(text, style=""):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent; {style}")
    return label


def _button(text, slot, style=BUTTON_STYLE):
    button = QPushButton(text)
    button.setMinimumHeight(36)
    button.setStyleSheet(style + " QPushButton { padding: 0 10px; }")
    button.clicked.connect(slot)
    return button


def _icon_toggles(choices, current, slot):
    """A row of exclusive icon buttons, (value, name, icon file) each (the
    name is the tooltip and accessible name; not written under them, to
    keep the panel short)."""
    box = QVBoxLayout()
    box.setSpacing(4)
    row = QHBoxLayout()
    row.setSpacing(6)
    group = QButtonGroup(row)
    for value, name, icon in choices:
        button = QPushButton()
        button.setIcon(_icon(icon))
        button.setIconSize(QSize(26, 26))
        button.setToolTip(name)
        button.setAccessibleName(name)
        button.setCheckable(True)
        button.setChecked(value == current)
        button.setFixedSize(46, 40)
        button.setStyleSheet(TOGGLE_STYLE)
        button.clicked.connect(lambda _c=False, v=value: slot(v))
        group.addButton(button)
        row.addWidget(button)
    row.addStretch(1)
    box.addLayout(row)
    box.group = group
    return box


def _toggles(choices, current, slot):
    """A row of exclusive toggle buttons: (value, text) pairs."""
    row = QHBoxLayout()
    row.setSpacing(4)
    group = QButtonGroup(row)
    for value, text in choices:
        button = QPushButton(text)
        button.setCheckable(True)
        button.setChecked(value == current)
        button.setMinimumHeight(34)
        button.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 0 6px; font-size: 12px; }")
        button.clicked.connect(lambda _c=False, v=value: slot(v))
        group.addButton(button)
        row.addWidget(button)
    row.group = group  # kept with the row
    return row


def _properties_look(design):
    """This panel's colours: Settings > Design > Viewport > Properties
    Panel (theme or white), not the buttons' 3D View Panels colour. An
    app from before that setting: the theme's."""
    return design.get("properties_look", "theme")


class ViewPanel(QFrame):
    def __init__(self, plugin, view, parent=None):
        super().__init__(parent)
        self.setObjectName("viewPanel")
        self.setStyleSheet(_FRAME)
        self.setFixedWidth(WIDTH)
        self._plugin = plugin
        self._sketcher = plugin.sketcher
        self._view = view
        self._folded = False
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(6)
        head = QHBoxLayout()
        self._title = QLabel()
        self._title.setStyleSheet(f"color: {TEXT_STRONG}; font-size: 15px; font-weight: 700; background: transparent;")
        head.addWidget(self._title, stretch=1)
        self._fold = QToolButton()
        self._fold.setFixedSize(34, 34)
        self._fold.setStyleSheet(BUTTON_STYLE.replace("QPushButton", "QToolButton"))
        self._fold.clicked.connect(self._toggle_fold)
        head.addWidget(self._fold)
        root.addLayout(head)
        self._body = QWidget()
        self._body.setObjectName("viewPanelBody")
        self._body.setStyleSheet("QWidget#viewPanelBody { background: transparent; }")
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, 0, 4, 0)
        self._body_layout.setSpacing(6)
        # The body scrolls when the 3D view is shorter than it (a laptop
        # screen, the portrait layout): its rows never squeeze together.
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.setWidget(self._body)
        root.addWidget(self._scroll)
        self._max_height = 10000
        self._message = _label("", f"color: {ACCENT}; font-size: 12px;")
        root.addWidget(self._message)
        self._extrude = plugin.extrude_tool
        self._edges = plugin.edge_tool
        self._planes = getattr(plugin, "plane_tool", None)
        self._dim_value = None          # the dimension's value field, when shown
        self._edge_size_spin = None     # Fillet / Chamfer's size field, when shown
        self._corner_size_spin = None   # the sketch Fillet / Chamfer's
        # The picked corners / edges lists: open or closed (closed at
        # first, so the size and OK stay in sight) and where each was
        # scrolled to, kept across the panel's refills.
        self._picks_open = {}
        self._picks_scroll = {}
        self._picks_area = {}
        self._dim_axis = None
        # The value box next to the dimension being typed, on the 3D view.
        self.dim_popup = DimensionPopup(self, view)
        if hasattr(view, "sketchCameraMoved"):
            view.sketchCameraMoved.connect(self.dim_popup.follow)
        if hasattr(view, "sketchEnterPressed"):
            view.sketchEnterPressed.connect(self._enter_in_view)
        # A right click confirms as Enter does (a CAD habit); typed digits
        # with the view focused go to the open value box.
        if hasattr(view, "sketchRightClicked"):
            view.sketchRightClicked.connect(self._enter_in_view)
        if hasattr(view, "sketchValueTyped"):
            view.sketchValueTyped.connect(self._type_in_value_box)
            view.value_box_hook = self._value_box_open
        self._sketcher.changed.connect(self.refresh)
        self._sketcher.message.connect(self._on_message)
        self._extrude.changed.connect(self.refresh)
        self._extrude.dragged.connect(self._on_extrude_dragged)
        self._extrude.message.connect(self._on_message)
        self._edges.changed.connect(self.refresh)
        self._edges.message.connect(self._on_message)
        if self._planes is not None:
            self._planes.changed.connect(self.refresh)
            self._planes.message.connect(self._on_message)
        if hasattr(view, "arrowMoved"):
            view.arrowMoved.connect(self._on_arrow)
        if hasattr(view, "arrowReleased"):
            view.arrowReleased.connect(self._on_arrow_released)
        view.selectionChanged.connect(self._on_selection)
        # Settings > Design > Viewport: the look and the dimensions; a save
        # there comes back through _on_design_view.
        self._design = design_view_config.load()
        self._look = look_colors(_properties_look(self._design))
        self._send_dimension_look()
        design_view_config.add_listener(self._on_design_view)
        self.refresh()

    # -- updates ----------------------------------------------------------------

    def _send_dimension_look(self):
        d = self._design
        sk.set_text_px(d["dimension_text_px"])
        if hasattr(self._view, "set_design_look"):
            color = CAD_DIMENSION_COLORS.get(d["dimension_color"], CAD_DIMENSION_COLORS["violet"])
            self._view.set_design_look(color, d["dimension_text_px"])

    def _on_design_view(self, values):
        """Settings saved: the dimensions drawn again, the panels restyled."""
        self._design = design_view_config.clean(values)
        self._look = look_colors(_properties_look(self._design))
        self._send_dimension_look()
        if self._sketcher.sketch is not None:
            self._sketcher.redraw()
        self.dim_popup.restyle()
        self.refresh()

    def apply_look(self, widget):
        apply_look(widget, self._look)

    def _on_message(self, text):
        self._message.setText(text)
        self._message.setStyleSheet(f"color: {ACCENT}; font-size: 12px; background: transparent;")
        self._view.place_overlay()

    def _on_selection(self, picked):
        # To Object waits for a face, Offset Plane for its plane: the tap
        # picks it, it is not a selection.
        if self._extrude.pick_target(picked) or (self._planes is not None and self._planes.pick(picked)):
            self._view.clear_selection()
            return
        self.refresh()

    def _on_arrow_released(self, key):
        """Extrude's arrow let go: the preview part is built at its value
        (while dragged only the change showed, see-through)."""
        if key in ("extrude", "extrude2"):
            self._extrude.end_drag()

    def _on_arrow(self, key, value):
        """A drag arrow in the view pulled: Extrude's distances (side one,
        side two) or the plane's."""
        if key == "extrude" and self._extrude.active:
            self._extrude.drag_distance(value)
        elif key == "extrude2" and self._extrude.active:
            self._extrude.drag_distance2(value)
        elif key == "plane" and self._planes is not None and self._planes.active:
            try:
                self._planes.set_distance(value, from_arrow=True)
            except ValueError as exc:
                self._show_error(str(exc))

    def _toggle_fold(self):
        self._folded = not self._folded
        self.refresh()

    def _on_extrude_dragged(self):
        """An extrude arrow moved: its distance fields follow, in place."""
        v = self._extrude.values
        for spin, key in ((self._distance_spin, "distance"), (self._distance2_spin, "distance2")):
            if spin is not None:
                spin.blockSignals(True)
                spin.setValue(v[key])
                spin.blockSignals(False)

    def refresh(self):
        # The form's distance fields (an arrow drag sets them in place).
        self._distance_spin = self._distance2_spin = None
        self._edge_size_spin = None
        self._corner_size_spin = None
        state = self._sketcher.state
        picked = self._view.selection() if self._view is not None else None
        planing = state == "idle" and self._planes is not None and self._planes.active
        extruding = state == "idle" and not planing and self._extrude.active
        edging = state == "idle" and not extruding and not planing and self._edges.active()
        self._clear()
        self._dim_value = None
        if state == "sketching":
            self._title.setText(self._sketcher.sketch_name())
            self._fill_sketch()
        elif state == "picking":
            self._title.setText("New Sketch")
            self._fill_plane_pick()
        elif planing:
            self._title.setText(self._planes.title())
            self._fill_plane()
        elif extruding:
            self._title.setText(self._extrude.title())
            self._fill_extrude()
        elif edging:
            self._fill_edges()
        elif picked is not None:
            self._title.setText("Selection")
            self._fill_selection(picked)
        self._body_layout.addStretch(1)
        apply_look(self, self._look)
        self.dim_popup.update_for(self._sketcher.dimension_for_box() if state == "sketching" else None)
        self.setVisible(state in ("sketching", "picking") or planing or extruding or edging or picked is not None)
        self._fold.setText("⌄" if self._folded else "⌃")
        self._scroll.setVisible(not self._folded)
        self._message.setVisible(not self._folded and bool(self._message.text()))
        self._fit()
        self._view.place_overlay()

    def set_max_height(self, height):
        """The 3D view's room for the panel (CadView._place_overlays)."""
        height = max(120, int(height))
        if height != self._max_height:
            self._max_height = height
            self._fit()

    def _fit(self):
        """The scroll area as tall as the body, up to the room the view
        gives. Rows added to a shown panel stay hidden until the next event
        (Qt shows them then), so the body measured nothing and the panel
        kept its old height: the rows squeezed on top of each other. They
        are shown now, before measuring (not ones hidden on purpose)."""
        for child in self._body.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            if not child.testAttribute(Qt.WA_WState_ExplicitShowHide):
                child.show()
        self._body_layout.activate()
        need = self._body.sizeHint().height()
        other = 8 + 10 + 34 + self.layout().spacing() * 2
        if self._message.isVisibleTo(self):
            other += self._message.sizeHint().height()
        self._scroll.setFixedHeight(max(40, min(need, self._max_height - other)))
        self.layout().invalidate()
        self.layout().activate()

    def _clear(self):
        layout = self._body_layout
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout() is not None:
                _clear_layout(item.layout())

    # -- New Sketch: the plane ----------------------------------------------------

    _PLANE_TIPS = {"XY": "Top: X to the right, Y away", "XZ": "Front: X to the right, Z up",
                   "YZ": "Right side: Y to the right, Z up"}

    def _fill_plane_pick(self):
        """The plane to sketch on: an origin plane's button, or a tap on
        an origin plane or a flat face of the part (a plane from what is
        picked), moved by Offset along its normal."""
        s, layout = self._sketcher, self._body_layout
        layout.addWidget(_label("PLANE", _SECTION))
        row = QHBoxLayout()
        row.setSpacing(6)
        for name in ("XY", "XZ", "YZ"):
            button = _button(name, lambda _c=False, n=name: s.choose_plane(n), TOGGLE_STYLE)
            button.setToolTip(self._PLANE_TIPS[name])
            row.addWidget(button)
        layout.addLayout(row)
        layout.addWidget(_label("Or tap a plane in the axes gizmo (bottom left) or a flat face of the part: "
                                "the sketch plane goes on it.", f"color: {TEXT_MUTED}; font-size: 12px;"))
        row = QHBoxLayout()
        row.addWidget(_label("Offset", f"color: {TEXT_MUTED}; font-size: 12px;"))
        offset = _spin(s.plane_offset, -5000.0, 5000.0)
        offset.setMinimumWidth(_FIELD_MIN_WIDTH)
        offset.setToolTip("Moves the new plane along its normal (an offset plane); 0: on the plane or face.")
        offset.valueChanged.connect(s.set_plane_offset)
        row.addWidget(offset, stretch=1)
        layout.addLayout(row)
        layout.addWidget(_button("Cancel", s.cancel))

    # -- sketching ----------------------------------------------------------------

    def _fill_sketch(self):
        s, layout = self._sketcher, self._body_layout
        # A dimension being set has nothing here: its value box by it on
        # the sketch takes Enter / Esc (Backspace deletes), and the
        # on-screen keyboard has both keys (DimensionPopup).
        count = len(s.sketch.entities) if s.sketch is not None else 0
        layout.addWidget(_label("No geometry yet" if not count else f"{count} shape{'s' if count != 1 else ''}",
                                f"color: {TEXT_MUTED};"))
        if count:
            layout.addWidget(self._freedom_bar(*self._sketch_freedom(s.sketch)))
        layout.addWidget(_label("FEATURE OPTIONS", _SECTION))
        layout.addWidget(_label(_TOOL_NAMES.get(s.tool, s.tool.title()), "font-weight: 600;"))
        # Each drawing tool's ways of drawing, as icon buttons.
        for tool, modes, current, slot in (("line", _LINE_MODES, s.line_mode, s.set_line_mode),
                                           ("rectangle", _RECT_MODES, s.rect_mode, s.set_rect_mode),
                                           ("circle", _CIRCLE_MODES, s.circle_mode, s.set_circle_mode),
                                           ("arc", _ARC_MODES, s.arc_mode, s.set_arc_mode),
                                           ("xline", _XLINE_MODES, s.xline_mode, s.set_xline_mode)):
            if s.tool == tool:
                layout.addLayout(_icon_toggles(modes, current, slot))
        if s.tool == "constraint":
            self._fill_constraint_kinds()
        if s.tool in _OP_TOOLS:
            self._fill_op()
        if s.tool not in ("dimension", "select", "constraint", "trim", "xline") + _OP_TOOLS:
            layout.addLayout(_toggles(_LINE_TYPES, s.construction, s.set_construction))
        for text, on, slot in (("Dimensions", s.show_dims, s.set_show_dims),
                               ("Size new shapes", s.auto_dims, s.set_auto_dims),
                               ("Constraints", s.show_cons, s.set_show_cons),
                               ("Points", s.show_points, s.set_show_points),
                               ("Snap", s.snap_on, s.set_snap),
                               ("Construction mode (X)", s.construction, s.set_construction)):
            box = QCheckBox(text)
            box.setStyleSheet(CHECKBOX_STYLE)
            box.setMinimumHeight(30)
            box.setChecked(on)
            box.toggled.connect(slot)
            layout.addWidget(box)
        row = QHBoxLayout()
        row.addWidget(_label("Snap grid", f"color: {TEXT_MUTED}; font-size: 12px;"))
        grid = QComboBox()
        _combo_style(grid)
        grid.setMinimumHeight(32)
        for step in (0.1, 0.5, 1.0, 5.0, 10.0):
            grid.addItem(f"{step:g} mm", step)
        grid.setCurrentIndex(max(0, grid.findData(s.grid_step)))
        grid.setEnabled(s.snap_on)
        grid.currentIndexChanged.connect(lambda _i, g=grid: setattr(s, "grid_step", float(g.currentData())))
        row.addWidget(grid, stretch=1)
        row.addWidget(_button("Undo Last", s.undo_last))
        layout.addLayout(row)
        self._fill_last_entity()
        layout.addWidget(_button("Finish Sketch", self._finish, PLAY_BUTTON_STYLE))
        row = QHBoxLayout()
        row.addWidget(_button("Cancel", s.cancel))
        row.addWidget(_button("Look At", s.look_at))
        layout.addLayout(row)

    def _fill_constraint_kinds(self):
        """The Constraint tool's kinds: icon buttons, the current one
        checked, and what to tap for it."""
        s = self._sketcher
        grid = QGridLayout()
        grid.setSpacing(4)
        width = (WIDTH - 2 * 12 - (_KIND_COLUMNS - 1) * 4) // _KIND_COLUMNS
        for n, (kind, name) in enumerate(sk.CONSTRAINT_NAMES.items()):
            button = QToolButton()
            button.setText(name)
            button.setIcon(_icon(f"con_{kind}"))
            button.setIconSize(QSize(22, 22))
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setStyleSheet(_TOOL)
            button.setCheckable(True)
            button.setChecked(kind == s.con_kind)
            button.setFixedSize(width, 52)
            button.setToolTip(sk.CONSTRAINT_HINTS[kind])
            button.clicked.connect(lambda _c=False, k=kind: s.set_constraint_kind(k))
            grid.addWidget(button, *divmod(n, _KIND_COLUMNS))
        self._body_layout.addLayout(grid)
        self._body_layout.addWidget(_label(sk.CONSTRAINT_HINTS[s.con_kind], f"color: {TEXT_MUTED}; font-size: 12px;"))
        if s.con_picks:
            row = QHBoxLayout()
            row.addWidget(_label(f"{len(s.con_picks)} picked", f"color: {TEXT_MUTED}; font-size: 12px;"), stretch=1)
            row.addWidget(_button("Clear", s.cancel_entity))
            self._body_layout.addLayout(row)

    def _picked_list(self, key, word, rows, clear_slot):
        """The picked items' header "▸ N WORDS" (tap: open / close) with
        Clear, and, open, their rows in a list that scrolls. `rows`:
        (name, value text, remove slot) each."""
        layout = self._body_layout
        n = len(rows)
        is_open = self._picks_open.get(key, False)
        head = QHBoxLayout()
        toggle = QPushButton()      # a QToolButton won't align its text left
        toggle.setText(f"{'▾' if is_open else '▸'}  {n} {word}{'S' if n != 1 else ''}")
        toggle.setStyleSheet(_PICK_HEAD)
        toggle.setMinimumHeight(34)
        toggle.setCursor(Qt.PointingHandCursor)
        # The heading takes the row; Clear keeps its own size.
        toggle.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        toggle.setAccessibleName(f"{'Close' if is_open else 'Open'} the {word.lower()} list")
        toggle.clicked.connect(lambda _c=False, k=key: self._toggle_picks(k))
        head.addWidget(toggle, stretch=1)
        clear = _button("Clear", clear_slot, BUTTON_STYLE + " QPushButton { font-size: 12px; }")
        clear.setMinimumHeight(34)
        head.addWidget(clear)
        layout.addLayout(head)
        self._picks_area.pop(key, None)
        if not is_open:
            return
        holder = QWidget()
        holder.setObjectName("pickList")
        holder.setStyleSheet("QWidget#pickList { background: transparent; }")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 4, 0)
        column.setSpacing(2)
        for name, value, remove in rows:
            line = QWidget()
            line.setFixedHeight(_PICK_ROW_HEIGHT)
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            row.addWidget(_label(name, "font-size: 12px;"), stretch=1)
            row.addWidget(_label(value, f"color: {TEXT_MUTED}; font-size: 12px;"))
            drop = QPushButton("✕")
            drop.setFixedSize(_PICK_DROP_SIZE, _PICK_DROP_SIZE)
            drop.setStyleSheet(_PICK_DROP)
            drop.setAccessibleName(f"Remove {name.lower()}")
            drop.clicked.connect(remove)
            row.addWidget(drop)
            column.addWidget(line)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea { background: transparent; }")
        area.viewport().setStyleSheet("background: transparent;")
        area.setWidget(holder)
        shown = min(n, _PICK_LIST_ROWS)
        area.setFixedHeight(shown * _PICK_ROW_HEIGHT + max(shown - 1, 0) * 2)
        layout.addWidget(area)
        # Removing a row refills the panel: the list stays where it was.
        bar = area.verticalScrollBar()
        bar.rangeChanged.connect(lambda _lo, _hi, b=bar, k=key: b.setValue(self._picks_scroll.get(k, 0)))
        bar.valueChanged.connect(lambda value, k=key: self._picks_scroll.__setitem__(k, value))
        self._picks_area[key] = area

    def _toggle_picks(self, key):
        self._picks_open[key] = not self._picks_open.get(key, False)
        self.refresh()

    def _fill_corners(self):
        """Sketch Fillet / Chamfer: no mode to choose (the pointer shows
        what a tap takes, a drag draws a box: sketcher.py), so only the
        picked corners (with Clear) and the size with its OK - the room
        goes to the sketch."""
        s, layout = self._sketcher, self._body_layout
        picked = s.op["corners"]
        n = len(picked)
        if n:
            self._picked_list("corners", "CORNER", [
                (f"Corner {k + 1}", f"{u:.2f}, {v:.2f}", lambda _c=False, i=k: s.remove_corner(i))
                for k, (u, v) in enumerate(picked)], s.clear_op)
        fillet = s.tool == "sketch_fillet"
        key = "radius" if fillet else "chamfer"
        layout.addWidget(_label("RADIUS" if fillet else "DISTANCE", _SECTION))
        row = QHBoxLayout()
        size = _spin(s.op_values[key], 0.01, 10000.0)
        size.setMinimumWidth(_FIELD_MIN_WIDTH)
        size.valueChanged.connect(lambda value, k=key: s.set_op_value(k, value))
        size.editingFinished.connect(self._on_corner_size_entered)
        self._corner_size_spin = size
        row.addWidget(size, stretch=1)
        ok = _button("OK", self._apply_corners, PLAY_BUTTON_STYLE)
        ok.setEnabled(bool(n))
        row.addWidget(ok)
        layout.addLayout(row)

    def _on_corner_size_entered(self):
        # Enter in the field applies; leaving it (a tap on the sketch) doesn't.
        spin = self._corner_size_spin
        if spin is not None and spin.hasFocus() and self._sketcher.op["corners"]:
            self._apply_corners()

    def _apply_corners(self):
        s, spin = self._sketcher, self._corner_size_spin
        if spin is not None:
            s.set_op_value("radius" if s.tool == "sketch_fillet" else "chamfer", spin.value())
        s.apply_op()

    def _op_field(self, grid, row, col, label, key, low, high, decimals=3, suffix=" mm"):
        s = self._sketcher
        grid.addWidget(_label(label, f"color: {TEXT_MUTED}; font-size: 11px;"), row * 2, col)
        box = _spin(s.op_values[key], low, high, decimals, suffix)
        box.setMinimumWidth(_FIELD_MIN_WIDTH)
        box.valueChanged.connect(lambda value, k=key: s.set_op_value(k, value))
        grid.addWidget(box, row * 2 + 1, col)

    def _fill_op(self):
        """A Modify / Pattern tool: what to pick, its values, Clear and OK
        (Fillet / Chamfer: _fill_corners)."""
        s, layout = self._sketcher, self._body_layout
        o = s.op
        fields = QGridLayout()
        fields.setHorizontalSpacing(6)
        if s.tool in ("sketch_fillet", "sketch_chamfer"):
            self._fill_corners()
            return
        picks = [("objects", f"Objects ({len(o['objects'])})")]
        if s.tool == "mirror":
            picks.append(("line", "Mirror line (picked)" if o["line"] is not None else "Mirror line"))
        elif s.tool == "circular":
            picks.append(("centre", "Centre (picked)" if o["centre"] is not None else "Centre point"))
        if len(picks) > 1:
            layout.addLayout(_toggles(picks, o["pick"], s.set_op_pick))
        else:
            layout.addWidget(_label(f"Objects: {len(o['objects'])} picked", f"color: {TEXT_MUTED}; font-size: 12px;"))
        if s.tool == "circular":
            self._op_field(fields, 0, 0, "Count", "count", 2, 100, 0, "")
            self._op_field(fields, 0, 1, "Angle", "angle", 0.1, 360.0, 1, " °")
        elif s.tool == "rectangular":
            self._op_field(fields, 0, 0, "Count X", "nx", 1, 100, 0, "")
            self._op_field(fields, 0, 1, "Spacing X", "dx", -10000.0, 10000.0)
            self._op_field(fields, 1, 0, "Count Y", "ny", 1, 100, 0, "")
            self._op_field(fields, 1, 1, "Spacing Y", "dy", -10000.0, 10000.0)
        elif s.tool == "offset":
            self._op_field(fields, 0, 0, "Distance", "distance", 0.001, 10000.0)
            flip = QCheckBox("Flip")
            flip.setStyleSheet(CHECKBOX_STYLE)
            flip.setMinimumHeight(30)
            flip.setChecked(s.op_values["flip"])
            flip.toggled.connect(lambda on: s.set_op_value("flip", on))
            fields.addWidget(flip, 1, 1)
        layout.addLayout(fields)
        row = QHBoxLayout()
        row.addWidget(_button("Clear", s.clear_op))
        row.addWidget(_button("OK", s.apply_op, PLAY_BUTTON_STYLE))
        layout.addLayout(row)

    def _fill_last_entity(self):
        s = self._sketcher
        con = s.selected_constraint()
        if con is not None:
            row = QHBoxLayout()
            name = sk.CONSTRAINT_NAMES.get(s.sketch.cons[con]["kind"], "Constraint")
            row.addWidget(_label(f"Selected constraint: {name}", f"color: {TEXT_MUTED}; font-size: 12px;"),
                          stretch=1)
            row.addWidget(_button("Delete", s.delete_selected, STOP_BUTTON_STYLE))
            self._body_layout.addLayout(row)
            return
        if s.tool == "constraint":
            return
        several = s.selected_entities() if s.selected is not None and s.selected[0] == "entities" else []
        if several:
            # A box selection: what to do with them all.
            row = QHBoxLayout()
            row.addWidget(_label(f"{len(several)} shapes selected", f"color: {TEXT_MUTED}; font-size: 12px;"),
                          stretch=1)
            row.addWidget(_button("Delete", s.delete_selected, STOP_BUTTON_STYLE))
            self._body_layout.addLayout(row)
            all_guides = all(s.sketch.entities[i].get("construction") for i in several)
            self._body_layout.addLayout(_toggles(_LINE_TYPES, all_guides, s.set_selected_construction))
            return
        selecting = s.tool == "select"
        picked = s.selected_dimension() if selecting else None
        if picked is not None:
            dim = s.sketch.dims[picked]
            row = QHBoxLayout()
            row.addWidget(_label(f"Selected dimension: {self._DIM_NAMES.get(dim['kind'], 'Value').lower()} "
                                 f"{sk.dimension_text(dim)}", f"color: {TEXT_MUTED}; font-size: 12px;"), stretch=1)
            self._body_layout.addLayout(row)
            row = QHBoxLayout()
            row.addWidget(_button("Change Value", lambda: s.edit_dimension(picked)))
            row.addWidget(_button("Delete", s.delete_selected, STOP_BUTTON_STYLE))
            self._body_layout.addLayout(row)
            return
        if selecting and s.selected_index() is None:
            return
        entity = s.last_entity()
        if entity is None:
            return
        name = "rectangle" if entity["kind"] == "rect" else entity["kind"]
        if entity.get("construction"):
            name += " (construction)"
        row = QHBoxLayout()
        row.addWidget(_label(f"{'Selected' if selecting else 'Last'} {name}:",
                             f"color: {TEXT_MUTED}; font-size: 12px;"), stretch=1)
        if selecting:
            row.addWidget(_button("Delete", s.delete_selected, STOP_BUTTON_STYLE))
        self._body_layout.addLayout(row)
        if selecting:
            # One shape: turn it into a construction line (or back), as a box
            # selection can.
            self._body_layout.addLayout(_toggles(_LINE_TYPES, bool(entity.get("construction")),
                                                 s.set_selected_construction))
        fields = QGridLayout()
        fields.setHorizontalSpacing(6)
        values = _entity_values(entity)
        for n, (key, label) in enumerate(_FIELDS[entity["kind"]]):
            row, col = divmod(n, 2)
            fields.addWidget(_label(label, f"color: {TEXT_MUTED}; font-size: 11px;"), row * 2, col)
            angle = key in ("a0", "a1")
            box = _spin(values[key], -360.0 if angle else -100000.0, 360.0 if angle else 100000.0,
                        2 if angle else 3, "" if angle else " mm")
            if key in ("w", "h", "d", "r"):
                box.setMinimum(0.01)
            # Its size hint is the widest value it allows (-100000.000 mm):
            # two of those overflow the panel. Half its width each is plenty.
            box.setMinimumWidth(_FIELD_MIN_WIDTH)
            box.setProperty("key", key)
            box.valueChanged.connect(self._on_value)
            fields.addWidget(box, row * 2 + 1, col)
        self._body_layout.addLayout(fields)

    def _on_value(self, value):
        try:
            self._sketcher.set_last_value(self.sender().property("key"), value)
        except ValueError as exc:
            self._message.setText(str(exc))
            self._message.setStyleSheet(f"color: {STATUS_HIGH}; font-size: 12px; background: transparent;")
            self._message.setVisible(True)

    def _finish(self):
        # The sketch then waits for Extrude in the toolbar.
        self._sketcher.finish_sketch()

    # -- extrude ----------------------------------------------------------------------

    def _fill_extrude(self):
        tool, layout = self._extrude, self._body_layout
        v = tool.values
        feature = tool.feature()
        if feature is not None:
            from .sketch import describe  # noqa: PLC0415

            hint = describe(feature)
        else:
            hint = f"{self._sketcher.sketch_name()} · {tool.describe_new()}"
        layout.addWidget(_label(hint, f"color: {TEXT_MUTED}; font-size: 12px;"))
        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        form.setColumnStretch(1, 1)
        rows = []
        name = QLineEdit(v["name"])
        name.setPlaceholderText(feature.get("name", "") if feature is not None else tool.default_name())
        name.setMaxLength(sk.MAX_NAME)
        name.setMinimumHeight(32)
        name.setStyleSheet(_LINE_FIELD)
        name.editingFinished.connect(lambda field=name: self._extrude_text("name", field))
        rows.append(("Name", name))
        rows.append(("Direction", self._extrude_combo(_DIRECTIONS, v["direction"], "direction")))
        rows.append(("Extent Type", self._extrude_combo(_EXTENTS, v["extent"], "extent")))
        if v["extent"] == "distance":
            distance = _spin(v["distance"], 0.01, 5000.0)
            distance.setMinimumWidth(_FIELD_MIN_WIDTH)
            distance.valueChanged.connect(self._on_distance)
            self._distance_spin = distance
            rows.append((_side_label("Distance", (1, 2) if v["direction"] == "symmetric" else
                                     (1,) if v["direction"] == "two" else ()), distance))
            if v["direction"] == "two":
                distance2 = _spin(v["distance2"], 0.01, 5000.0)
                distance2.setMinimumWidth(_FIELD_MIN_WIDTH)
                distance2.valueChanged.connect(lambda value: self._extrude.set_value("distance2", value))
                self._distance2_spin = distance2
                rows.append((_side_label("Distance 2", (2,)), distance2))
        elif v["extent"] == "to":
            picked = v["to"] is not None
            rows.append(("Object", _label("Face picked" if picked else "Tap a face in the view",
                                          f"color: {TEXT_COLOR if picked else START_LINE_ORANGE}; "
                                          "font-size: 12px;")))
        rows.append(("Operation", self._extrude_combo(_OPERATIONS, v["mode"], "mode")))
        for n, (text, widget) in enumerate(rows):
            label = _label(text, f"color: {TEXT_MUTED}; font-size: 12px;")
            label.setTextFormat(Qt.RichText if text.startswith("<") else Qt.PlainText)
            form.addWidget(label, n, 0)
            form.addWidget(widget, n, 1)
        layout.addLayout(form)
        if v["direction"] == "symmetric" and v["extent"] == "distance":
            layout.addWidget(_label("Symmetric: the distance on each side of the sketch.",
                                    f"color: {TEXT_MUTED}; font-size: 11px;"))
        flip = QCheckBox("Reverse Direction")
        flip.setStyleSheet(CHECKBOX_STYLE)
        flip.setMinimumHeight(30)
        flip.setChecked(v["flip"])
        flip.toggled.connect(lambda on: tool.set_value("flip", bool(on)))
        layout.addWidget(flip)
        if v["mode"] == "new":
            row = QHBoxLayout()
            row.addWidget(_label("Body Name", f"color: {TEXT_MUTED}; font-size: 12px;"))
            body = QLineEdit(v["body"])
            body.setPlaceholderText("Named automatically")
            body.setMaxLength(sk.MAX_NAME)
            body.setMinimumHeight(32)
            body.setStyleSheet(_LINE_FIELD)
            body.editingFinished.connect(lambda field=body: self._extrude_text("body", field))
            row.addWidget(body, stretch=1)
            layout.addLayout(row)
        if feature is not None:
            row = QHBoxLayout()
            row.addWidget(_button("Edit Sketch", tool.edit_sketch))
            row.addWidget(_button("Delete", tool.delete, STOP_BUTTON_STYLE))
            layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(_button("Cancel", tool.cancel))
        row.addWidget(_button("OK", self._apply_extrude, PLAY_BUTTON_STYLE))
        layout.addLayout(row)

    def _on_distance(self, value):
        self._extrude.set_value("distance", value)

    def _extrude_combo(self, choices, current, key):
        """A drop-down of (value, text) choices for an extrude value."""
        combo = QComboBox()
        _combo_style(combo)
        combo.setMinimumHeight(34)
        for value, text in choices:
            combo.addItem(text, value)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        combo.activated.connect(lambda _i, c=combo, k=key: self._extrude.set_value(k, c.currentData()))
        return combo

    def _extrude_text(self, key, field):
        try:
            self._extrude.set_value(key, field.text())
        except ValueError as exc:
            self._show_error(str(exc))

    def _apply_extrude(self):
        try:
            self._extrude.apply()
        except (ValueError, KeyError, IndexError) as exc:
            self._show_error(str(exc))

    # -- offset plane ----------------------------------------------------------------------

    def _fill_plane(self):
        """Offset Plane: the plane it is offset from (picked in the view:
        at the axes, a flat face, a construction plane; × picks another),
        the Distance (or the arrow in the view), then OK."""
        tool, layout = self._planes, self._body_layout
        layout.addWidget(_label("Pick a plane at the axes (XY, XZ, YZ), a flat face or a construction plane "
                                "in the view; set the distance or drag the arrow.",
                                f"color: {TEXT_MUTED}; font-size: 12px;"))
        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        form.setColumnStretch(1, 1)
        form.addWidget(_label("Plane", f"color: {TEXT_MUTED}; font-size: 12px;"), 0, 0)
        chip = QHBoxLayout()
        chip.setSpacing(4)
        picked = tool.ref is not None
        chip.addWidget(_label(tool.ref["label"] if picked else "Select",
                              f"color: {TEXT_STRONG if picked else START_LINE_ORANGE}; font-size: 13px;"
                              f" border: 1px solid {ACCENT if picked else BORDER}; border-radius: 4px;"
                              " padding: 6px 8px;"), stretch=1)
        if picked:
            clear = _button("×", tool.clear_ref)
            clear.setFixedWidth(36)
            clear.setToolTip("Pick another plane")
            chip.addWidget(clear)
        form.addLayout(chip, 0, 1)
        form.addWidget(_label("Distance", f"color: {TEXT_MUTED}; font-size: 12px;"), 1, 0)
        distance = _spin(tool.distance, -5000.0, 5000.0)
        distance.setMinimumWidth(_FIELD_MIN_WIDTH)
        distance.setEnabled(picked)
        distance.valueChanged.connect(self._on_plane_distance)
        form.addWidget(distance, 1, 1)
        layout.addLayout(form)
        if tool.editing is not None:
            layout.addWidget(_button("Delete", tool.delete, STOP_BUTTON_STYLE))
        row = QHBoxLayout()
        row.addWidget(_button("Cancel", tool.cancel))
        ok = _button("OK", self._apply_plane, PLAY_BUTTON_STYLE)
        ok.setEnabled(picked)
        row.addWidget(ok)
        layout.addLayout(row)

    def _on_plane_distance(self, value):
        try:
            self._planes.set_distance(value)
        except ValueError as exc:
            self._show_error(str(exc))

    def _apply_plane(self):
        try:
            self._planes.apply()
        except ValueError as exc:
            self._show_error(str(exc))

    # -- fillet / chamfer -----------------------------------------------------------------

    def _fill_edges(self):
        from .edge_tool import KINDS  # noqa: PLC0415

        tool, layout = self._edges, self._body_layout
        self._edge_size_spin = None
        kind = tool.form_kind()
        if kind not in KINDS:
            return
        name, size_name, _verb = KINDS[kind]
        feature = tool.feature()
        if feature is not None:
            model3d = (self._plugin.context.design.current() or {}).get("model3d", [])
            number = sum(1 for f in model3d[: tool.editing + 1] if f.get("type") == kind)
            self._title.setText(f"Edit {name}{number}")
            n = len(feature.get("edges", []))
            layout.addWidget(_label(f"{n} edge{'s' if n != 1 else ''} (kept)",
                                    f"color: {TEXT_MUTED}; font-size: 12px;"))
        else:
            self._title.setText(name)
            n = len(tool.selected)
            # No mode to choose: the pointer shows what a tap takes
            # (edge_tool.py). Only the picked edges, with Clear.
            if n:
                lengths = getattr(self._view, "edge_length", None)
                self._picked_list("edges", "EDGE", [
                    (f"Edge {index + 1}", f"{lengths(index) if lengths else 0.0:.2f} mm",
                     lambda _c=False, i=index: tool.remove_edge(i))
                    for index in tool.selected], tool.clear)
        # The size, with its own OK beside it (Enter does the same).
        layout.addWidget(_label(size_name.upper(), _SECTION))
        row = QHBoxLayout()
        size = _spin(tool.current_size(), 0.01, 1000.0)
        size.setMinimumWidth(_FIELD_MIN_WIDTH)
        size.valueChanged.connect(self._on_edge_size)
        size.editingFinished.connect(self._on_edge_size_entered)
        self._edge_size_spin = size
        row.addWidget(size, stretch=1)
        ok = _button("OK", self._apply_edges, PLAY_BUTTON_STYLE)
        ok.setEnabled(feature is not None or bool(n))
        row.addWidget(ok)
        layout.addLayout(row)
        row = QHBoxLayout()
        if feature is not None:
            row.addWidget(_button("Delete", tool.delete, STOP_BUTTON_STYLE))
        row.addWidget(_button("Cancel", tool.cancel))
        layout.addLayout(row)

    def _on_edge_size(self, value):
        self._edges.set_size(value)

    def _on_edge_size_entered(self):
        # Enter in the field applies; leaving it (a tap on the part) doesn't.
        spin = self._edge_size_spin
        if spin is not None and spin.hasFocus():
            self._apply_edges()

    def _apply_edges(self):
        spin = self._edge_size_spin
        try:
            if spin is not None and (self._edges.kind is not None or self._edges.editing is not None):
                self._edges.set_size(spin.value())
            self._edges.apply()
        except ValueError as exc:
            self._show_error(str(exc))

    # -- dimension --------------------------------------------------------------------

    _DIM_NAMES = {"length": "Length", "width": "Width", "height": "Height", "diameter": "Diameter",
                  "radius": "Radius", "distance": "Distance"}

    def _enter_in_view(self):
        """Enter with the 3D view focused: the open value box's value, or
        Fillet / Chamfer's OK."""
        if not self.dim_popup.isHidden():
            self._apply_dimension()
        elif (self._sketcher.state == "sketching" and self._sketcher.tool in ("sketch_fillet", "sketch_chamfer")
              and self._sketcher.op["corners"]):
            self._apply_corners()
        elif self._edges.active() and (self._edges.editing is not None or self._edges.selected):
            self._apply_edges()

    def _sketch_freedom(self, sketch):
        """(free, total) for the sketch as it is (constraints.freedom),
        kept until it changes: the panel is filled again often (each tool,
        each tap), the count needs the whole Jacobian."""
        key = repr((sketch.entities, sketch.dims, sketch.cons))
        if getattr(self, "_freedom_key", None) != key:
            try:
                result = cs.freedom(sketch.entities, sketch.dims, sketch.cons)
            except (ValueError, IndexError, KeyError, TypeError):
                result = None      # a sketch the solver can't read: no bar
            self._freedom_key, self._freedom = key, result
        return self._freedom or (None, None)

    @staticmethod
    def _freedom_bar(free, total):
        """How defined the sketch is: the share of its freedoms the
        dimensions and constraints fix: white while it fills (the theme's
        strong text: dark on the White theme, where white wouldn't show),
        the accent blue and "Fully defined" when nothing can move."""
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 2, 0, 2)
        column.setSpacing(3)
        if free is None or not total:
            box.hide()
            return box
        done = free == 0
        color = ACCENT if done else TEXT_STRONG
        bar = QProgressBar()
        bar.setRange(0, total)
        bar.setValue(total - free)
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        bar.setAccessibleName("Sketch definition")
        bar.setStyleSheet(
            f"QProgressBar {{ background-color: {BUTTON_BG}; border: 1px solid {BORDER}; border-radius: 4px; }}"
            f"QProgressBar::chunk {{ background-color: {color}; border-radius: 3px; }}")
        column.addWidget(bar)
        text = "Fully defined" if done else \
            f"Not fully defined: {free} degree{'s' if free != 1 else ''} of freedom left"
        label = _label(text, f"color: {ACCENT if done else TEXT_MUTED}; font-size: 12px;"
                             + (" font-weight: 600;" if done else ""))
        label.setWordWrap(True)
        column.addWidget(label)
        bar.setToolTip("Dimensions and constraints fix the sketch's shapes: full and blue when "
                       "nothing can move any more.")
        return box

    def _value_box_open(self):
        return not self.dim_popup.isHidden() and self.dim_popup.value_box is not None

    def _type_in_value_box(self, text):
        """A key typed in the 3D view while the value box is open: into the
        box (over the value when it is all selected, as when it opened),
        and the focus there, so Enter and the next keys go to it."""
        if not self._value_box_open():
            return
        box = self.dim_popup.value_box
        box.setFocus()
        box.lineEdit().insert(text)

    def _set_dim_axis(self, axis):
        self._dim_axis = axis

    def _apply_dimension(self):
        if self._dim_value is None:
            return
        # The text as typed: the box counts a value only at Enter or when it
        # loses the focus (no keyboard tracking), and a right click in the
        # view is neither.
        self._dim_value.interpretText()
        try:
            self._sketcher.apply_dimension(self._dim_value.value(), self._dim_axis)
        except ValueError as exc:
            self._show_error(str(exc))

    def _show_error(self, text):
        self._message.setText(text)
        self._message.setStyleSheet(f"color: {STATUS_HIGH}; font-size: 12px; background: transparent;")
        self._message.setVisible(True)
        self._fit()
        self._view.place_overlay()

    # -- selection ------------------------------------------------------------------

    def _fill_selection(self, picked):
        layout = self._body_layout
        kind, what = picked
        if kind == "point":
            x, y, z = what
            layout.addWidget(_label("Point", "font-weight: 600;"))
            layout.addWidget(_label(f"X {x:.3f}  Y {y:.3f}  Z {z:.3f} mm", f"color: {TEXT_MUTED};"))
        elif kind == "edge":
            layout.addWidget(_label(f"Edge {what + 1}", "font-weight: 600;"))
            layout.addWidget(_label(f"Length {self._view.edge_length(what):.3f} mm", f"color: {TEXT_MUTED};"))
        elif kind == "plane":
            layout.addWidget(_label(f"Origin plane {what}", "font-weight: 600;"))
            layout.addWidget(_button("New Sketch Here", self._sketcher.new_sketch, PLAY_BUTTON_STYLE))
        elif kind == "face":
            faces = self._plugin.faces
            face = faces[what] if 0 <= what < len(faces) else {}
            layout.addWidget(_label(f"Face {what + 1}", "font-weight: 600;"))
            if face.get("planar"):
                nx, ny, nz = face.get("normal", (0.0, 0.0, 0.0))
                layout.addWidget(_label(f"Flat, facing ({nx:.2f}, {ny:.2f}, {nz:.2f})", f"color: {TEXT_MUTED};"))
                if "area" in face:
                    layout.addWidget(_label(f"Area {face['area']:.2f} mm²", f"color: {TEXT_MUTED};"))
                layout.addWidget(_button("New Sketch Here", self._sketcher.new_sketch, PLAY_BUTTON_STYLE))
            else:
                layout.addWidget(_label("Curved", f"color: {TEXT_MUTED};"))
        layout.addWidget(_label("Esc clears the selection.", f"color: {TEXT_MUTED}; font-size: 11px;"))


_POPUP_FRAME = (
    "QFrame#dimPopup {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 8px;"
    "}"
)
# The value alone: the field on the sketch, no frame around it (a
# distance keeps _POPUP_FRAME, for its Aligned | Horiz. | Vert. row).
_POPUP_BARE = "QFrame#dimPopup { background: transparent; border: none; }"
_POPUP_RADIUS = 8
_FIELD_RADIUS = 4         # the value field's own corners (ribbon._FIELD)
_POPUP_WIDTH = 220      # with a distance's Aligned | Horiz. | Vert.
_POPUP_VALUE_WIDTH = 140  # the field alone: what it asks for 100000.000 mm
_POPUP_GAP = 18     # px between the dimension's text and the box


class DimensionPopup(QFrame):
    """The value of the dimension being added or changed, in a small box
    next to its text on the 3D view (a plain frame, the name and value on one row):
    only the value (and a distance's axis). Enter applies it, Esc drops it
    (the plugin's Esc shortcut, or this box's own key handling);
    Backspace in the view deletes an existing one. The floating panel
    (ViewPanel, which owns the actions) has the same as buttons for
    touch. It moves with the dimension as the view pans and zooms
    (CadView.sketchCameraMoved), and keeps the typed value while the
    dimension is dragged."""

    def __init__(self, panel, view):
        super().__init__(view if isinstance(view, QWidget) else None)
        self.setObjectName("dimPopup")
        self.setStyleSheet(_POPUP_FRAME)
        self.setFixedWidth(_POPUP_WIDTH)
        self._panel = panel
        self._view = view
        self._key = None
        self.value_box = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(6)
        self.hide()

    def restyle(self):
        """The panel look changed: restyled now (rebuilt at the next value)."""
        self._panel.apply_look(self)

    def _key_of(self, on_card):
        """Which dimension the box is for: the same one keeps its typed
        value (through a drag or a redraw); another one gets a new box."""
        if on_card is None:
            return None
        dim, existing = on_card
        if existing:
            return ("dim", self._panel._sketcher.dim_index)
        return ("new", dim["kind"], dim.get("entity"), repr(dim.get("a")), repr(dim.get("b")))

    def update_for(self, on_card):
        """Show the box for (dim, existing), or hide it (None)."""
        key = self._key_of(on_card)
        if key is None:
            self._key = None
            self.value_box = None
            self.hide()
            return
        if key != self._key or self.isHidden():
            self._key = key
            self._build(*on_card)
        self._panel._dim_value = self.value_box
        self.follow()

    def _build(self, dim, existing):
        layout = self.layout()
        _clear_layout(layout)
        panel = self._panel
        name = panel._DIM_NAMES.get(dim["kind"], "Value")
        # Only the value, no name (Width, Length...): the dimension it sits
        # by already says what it is, and a small box hides less of the
        # sketch. The name stays for screen readers and as the tooltip.
        row = QHBoxLayout()
        row.setSpacing(8)
        self.value_box = _spin(dim["value"], 0.0, 100000.0)
        self.value_box.setMinimumHeight(36)
        self.value_box.setAccessibleName(f"Change {name.lower()}" if existing else name)
        self.value_box.setToolTip(self.value_box.accessibleName())
        self.value_box.lineEdit().returnPressed.connect(panel._apply_dimension)
        row.addWidget(self.value_box, stretch=1)
        layout.addLayout(row)
        panel._dim_axis = dim.get("axis")
        if dim["kind"] == "distance":
            layout.addLayout(_toggles((("aligned", "Aligned"), ("horizontal", "Horiz."), ("vertical", "Vert.")),
                                      panel._dim_axis, panel._set_dim_axis))
        framed = dim["kind"] == "distance"
        self.setStyleSheet(_POPUP_FRAME if framed else _POPUP_BARE)
        layout.setContentsMargins(*((10, 8, 10, 10) if framed else (0, 0, 0, 0)))
        self.setFixedWidth(_POPUP_WIDTH if framed else _POPUP_VALUE_WIDTH)
        self._radius = _POPUP_RADIUS if framed else _FIELD_RADIUS
        for child in self.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            if not child.testAttribute(Qt.WA_WState_ExplicitShowHide):
                child.show()
        self._panel.apply_look(self)
        layout.activate()
        self.adjustSize()
        self.show()
        self.raise_()
        box = self.value_box
        # Ready to type over: the focus and the whole value selected, once
        # the box is on screen.
        QTimer.singleShot(0, lambda: (box.setFocus(), box.selectAll()) if box is self.value_box else None)

    def follow(self):
        """Next to the dimension's text (right of it, or left when the
        floating panel or the view's edge is there), inside the view."""
        if self.isHidden() or self.parentWidget() is None:
            return
        view = self.parentWidget()
        world = self._panel._sketcher.dimension_text_world()
        anchor = view.widget_pos(world) if world is not None and hasattr(view, "widget_pos") else None
        if anchor is None:
            anchor = QPoint(view.width() // 2, view.height() // 2)
        self.adjustSize()
        w, h = self.width(), self.height()
        panel = self._panel
        right_limit = view.width() - 4
        if panel.isVisible() and panel.parentWidget() is view:
            right_limit = min(right_limit, panel.x() - 4)
        ax, ay = anchor.x(), anchor.y()
        # Away from the sketch: on the side of the text facing out from the
        # drawing's middle, so the box covers neither the shapes nor the
        # dimension; then the other sides.
        centre_world = self._panel._sketcher.sketch_centre_world()
        centre = view.widget_pos(centre_world) if centre_world is not None and hasattr(view, "widget_pos") else None
        cx, cy = (centre.x(), centre.y()) if centre is not None else (ax - 1, ay - 1)
        right = (ax + _POPUP_GAP, ay - h // 2)
        left = (ax - _POPUP_GAP - w, ay - h // 2)
        below = (ax - w // 2, ay + _POPUP_GAP)
        above = (ax - w // 2, ay - _POPUP_GAP - h)
        sideways = [right, left] if ax >= cx else [left, right]
        upright = [below, above] if ay >= cy else [above, below]
        # Mostly beside the drawing (left or right of it): sideways first.
        order = sideways + upright if abs(ax - cx) >= abs(ay - cy) else upright + sideways
        for x, y in order:
            if 4 <= x and x + w <= right_limit and 4 <= y and y + h <= view.height() - 4:
                break
        else:
            x, y = order[0]
        x = max(4, min(x, right_limit - w))
        y = max(4, min(y, view.height() - h - 4))
        self.move(x, y)
        self.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Over the 3D view's own GL window nothing paints outside the
        # rounded frame: its corners showed what was drawn there before
        # (red specks). The mask cuts them off.
        path = QPainterPath()
        radius = getattr(self, "_radius", _POPUP_RADIUS)
        path.addRoundedRect(QRectF(self.rect()), radius, radius)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._panel._sketcher.cancel_dimension()
            return
        super().keyPressEvent(event)


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The CAD Kernel plugin's right-column panel while 3D is shown: toolbars
like a CAD program's ribbon, in groups with their name underneath.

- Model: Sketch (New Sketch), Create (Extrude, Revolve, Hole), Modify
  (Fillet, Chamfer, Shell, Press Pull).
- Sketch (after New Sketch, until Finish Sketch): Create (Line, Rectangle,
  Circle, Arc, X-Line), Modify (Trim, Offset, Fillet), Pattern (Mirror,
  Circular, Rectangular), Constrain (Dimension, Constraint: which one in
  the 3D view's panel).

Working now (phase 1): New Sketch (tap a flat face), Line, Rectangle,
Circle, Arc (with the mouse, snapped; values typed after), Finish Sketch,
and Extrude (Join / Cut). The other tools come in the next phases; they
are disabled and say so.
"""

from pathlib import Path

import shiboken6

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QFont, QFontMetrics, QIcon
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cnc_ui.theme import (
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    MENU_STYLE,
    PANEL_BG,
    STATUS_HIGH,
    TEXT_COLOR,
    TEXT_MUTED,
    TAB_STYLE,
    TEXT_STRONG,
)

ICONS = Path(__file__).resolve().parent / "icons"
_TOOL_W, _TOOL_H = 64, 62
_TOOL_FONT_PX = 11      # _TOOL's font-size
_SOON = "Coming in a next step."
_NODES_TIP = "This feature is made with nodes: change it in the Nodes view (top right)."

MODEL_GROUPS = (
    ("Workspace", (("workspace", "Design"),)),
    ("Sketch", (("new_sketch", "New Sketch"),)),
    ("Create", (("extrude", "Extrude"), ("revolve", "Revolve"), ("hole", "Hole"))),
    ("Construct", (("offset_plane", "Offset Plane"),)),
    ("Modify", (("fillet", "Fillet"), ("chamfer", "Chamfer"), ("shell", "Shell"), ("press_pull", "Press Pull"))),
)
SKETCH_GROUPS = (
    ("Select", (("select", "Select"),)),
    ("Create", (("line", "Line"), ("rectangle", "Rectangle"), ("circle", "Circle"), ("arc", "Arc"),
                ("spline", "Spline"), ("xline", "X-Line"), ("project", "Project"))),
    ("Modify", (("trim", "Trim"), ("offset", "Offset"), ("sketch_fillet", "Fillet"),
                ("sketch_chamfer", "Chamfer"))),
    ("Pattern", (("mirror", "Mirror"), ("circular", "Circular"), ("rectangular", "Rectangular"))),
    ("Constrain", (("dimension", "Dimension"), ("constraint", "Constraint"))),
)

_SKETCH_TOOLS = ("select", "line", "rectangle", "circle", "arc", "spline", "xline", "project", "trim", "offset", "sketch_fillet",
                 "sketch_chamfer", "mirror", "circular", "rectangular", "dimension", "constraint")

_RIBBON = (
    "QFrame#ribbon {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 6px;"
    "}"
)
_TOOL = (
    "QToolButton {"
    f"background: transparent; color: {TEXT_COLOR}; border: 1px solid transparent; border-radius: 6px;"
    "font-size: 11px; padding: 2px;"
    "}"
    f"QToolButton:hover {{ background-color: {BUTTON_HOVER}; border-color: {BORDER}; }}"
    f"QToolButton:pressed {{ background-color: {BUTTON_HOVER}; }}"
    f"QToolButton:checked {{ background-color: {BUTTON_HOVER}; border-color: {ACCENT}; }}"
    f"QToolButton:disabled {{ color: {TEXT_MUTED}; }}"
)


# New Sketch's menu (the small arrow on its right): what a new sketch is.
# The button itself starts a Sketch; 3D Sketch and Drawing come later.
SKETCH_KINDS = (
    ("new_sketch", "Sketch", "new_sketch", True),
    ("sketch_3d", "3D Sketch", "", False),
)
# The Workspace group (first): how the part is made. Design (the 3D
# tools, the default), Nodes (the graph in the toolbar's place) or a
# Drawing (later). Its big button shows the one in use.
WORKSPACES = (
    ("design", "Design", "design", True),
    ("node", "Nodes", "node", True),
    ("drawing", "Drawing", "drawing", False),
)
# A group's name under it ("Sketch ▾", "Workspace ▾") is its menu's
# button: small text, coloured on hover, a tap opens the menu.
_GROUP_MENU = (
    "QToolButton {"
    f"background: transparent; color: {TEXT_MUTED}; border: 1px solid transparent; border-radius: 4px;"
    "font-size: 11px; padding: 1px 6px;"
    "}"
    f"QToolButton:hover, QToolButton:pressed, QToolButton:open {{ color: {TEXT_STRONG}; "
    f"background-color: {BUTTON_HOVER}; border-color: {BORDER}; }}"
    "QToolButton::menu-indicator { width: 0px; image: none; }"
)


def _icon(name):
    path = ICONS / f"{name}.svg"
    return QIcon(str(path)) if path.is_file() else QIcon()


class Ribbon(QFrame):
    """One toolbar: groups of icon-over-text tools, the group's name under
    them, a thin line between groups."""

    toolClicked = Signal(str)

    def __init__(self, groups, enabled=(), parent=None):
        super().__init__(parent)
        self.setObjectName("ribbon")
        self.setStyleSheet(_RIBBON)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 6, 6, 4)
        row.setSpacing(0)
        self.buttons = {}
        self.group_labels = {}          # title -> (its layout, its name)
        for index, (title, tools) in enumerate(groups):
            if index:
                line = QFrame()
                line.setFixedWidth(1)
                line.setStyleSheet(f"background-color: {BORDER};")
                row.addSpacing(4)
                row.addWidget(line)
                row.addSpacing(4)
            group = QVBoxLayout()
            group.setSpacing(2)
            tools_row = QHBoxLayout()
            tools_row.setSpacing(0)
            for key, text in tools:
                button = QToolButton()
                button.setText(text)
                button.setIcon(_icon(key))
                button.setIconSize(QSize(26, 26))
                button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                button.setStyleSheet(_TOOL)
                # As wide as its name ("New Sketch", "Rectangular"), at least
                # _TOOL_W - measured in the font the button really draws it in:
                # the widget's own font is the app's larger one until the style
                # applies (names overlapped, "Rectangular" was cut), and the
                # controller's Desktop layout may raise _TOOL's 11 px so small
                # text stays readable (names were cut there too).
                button.ensurePolished()
                font = QFont(button.font())
                if font.pixelSize() <= 0:
                    font.setPixelSize(_TOOL_FONT_PX)
                text_width = QFontMetrics(font).horizontalAdvance(text) + 16
                button.setFixedSize(max(_TOOL_W, text_width), _TOOL_H)
                button.setEnabled(key in enabled)
                button.setToolTip(text if key in enabled else f"{text} - {_SOON}")
                button.clicked.connect(self._on_clicked)
                button.setProperty("tool", key)
                tools_row.addWidget(button)
                self.buttons[key] = button
            group.addLayout(tools_row)
            label = QLabel(title)
            label.setAlignment(Qt.AlignCenter)
            label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; background: transparent;")
            group.addWidget(label)
            self.group_labels[title] = (group, label)
            row.addLayout(group)
        row.addStretch(1)

    def set_icon(self, key, name):
        """Tool `key` drawn with icon `name` (the Workspace one changes)."""
        self.buttons[key].setIcon(_icon(name))

    def _on_clicked(self):
        self.toolClicked.emit(self.sender().property("tool"))


_FIELD = (
    "QDoubleSpinBox {"
    f"background-color: {BUTTON_BG}; color: {TEXT_STRONG}; border: 1px solid {BORDER}; "
    "border-radius: 4px; padding: 3px 6px; font-size: 13px;"
    "}"
)
# The values a drawn entity can be given by typing: (key, label).
_FIELDS = {
    "line": (("u1", "Start U"), ("v1", "Start V"), ("u2", "End U"), ("v2", "End V")),
    "rect": (("u1", "Corner U"), ("v1", "Corner V"), ("w", "Width"), ("h", "Height")),
    "circle": (("cu", "Centre U"), ("cv", "Centre V"), ("d", "Diameter")),
    "arc": (("cu", "Centre U"), ("cv", "Centre V"), ("r", "Radius"), ("a0", "Start °"), ("a1", "End °")),
    "spline": (),       # its points: drag them with Select, or hold them with constraints
}


def _spin(value, low, high, decimals=3, suffix=" mm"):
    box = QDoubleSpinBox()
    box.setRange(low, high)
    box.setDecimals(decimals)
    box.setValue(value)
    box.setSuffix(suffix)
    box.setMinimumHeight(32)
    box.setStyleSheet(_FIELD)
    box.setKeyboardTracking(False)   # a value counts once typed, not per digit
    return box


class CadModelPanel(QWidget):
    """The right column in 3D: the Browser (the design's tree, as tall as
    the column allows: double tap a feature to edit it, its eye suppresses
    it), the Fillet / Chamfer and Dimension cards (Delete while editing a
    fillet) and the part's figures. The toolbars go under the 3D view; the
    Extrude values are in the 3D view's floating panel (ExtrudeTool)."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self._sketcher = plugin.sketcher
        self._edges = plugin.edge_tool
        self._extrude = plugin.extrude_tool
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # No title or Undo / Redo here: the app's top bar has Undo / Redo
        # (CadDesignView.undo / redo) and the project's name.


        # The design as a tree (Origin, Body, Sketches), as in CAD programs.
        from .browser import Browser  # noqa: PLC0415

        self.browser = Browser(plugin, on_edit=self.edit_feature)
        # Two tabs: the Browser, and User Data (the controls bound to a
        # node-made part's inputs: sliders, fields, checkboxes...).
        from .user_data_panel import UserDataPanel  # noqa: PLC0415

        self.user_data = UserDataPanel(plugin)
        # Tabs (the app's TAB_STYLE, as the HAL page's Graph | HAL tree).
        self._pages = QTabWidget()
        self._pages.setStyleSheet(TAB_STYLE + " QTabWidget::pane { border: none; }")
        self._pages.setDocumentMode(True)
        # No base line: in document mode it ran along the top of the tab
        # row, a light line right of the tabs.
        self._pages.tabBar().setDrawBase(False)
        self._pages.addTab(self.browser, "Browser")
        self._pages.addTab(self.user_data, "User Data")
        # Claude: a chat that builds the part with nodes (chat_panel.py).
        self.chat = None
        if hasattr(plugin, "chat_log"):
            from .chat_panel import ChatPanel  # noqa: PLC0415

            self.chat = ChatPanel(plugin)
            self._pages.addTab(self.chat, "Claude")
        # The tree takes the column's height: the cards under it are short.
        root.addWidget(self._pages, stretch=1)

        self._toolbars = QStackedWidget()
        self.model_ribbon = Ribbon(MODEL_GROUPS, enabled=("new_sketch", "extrude", "offset_plane", "fillet",
                                                          "chamfer"))
        self._workspace_menu(self.model_ribbon)
        self._sketch_menu(self.model_ribbon)
        for key in ("extrude", "offset_plane", "fillet", "chamfer"):
            self.model_ribbon.buttons[key].setCheckable(True)
        self.sketch_ribbon = Ribbon(SKETCH_GROUPS,
                                    enabled=_SKETCH_TOOLS)
        for key in _SKETCH_TOOLS:
            self.sketch_ribbon.buttons[key].setCheckable(True)
        self.model_ribbon.toolClicked.connect(self._on_model_tool)
        self.sketch_ribbon.toolClicked.connect(self._on_sketch_tool)
        self._toolbars.addWidget(self.model_ribbon)
        self._toolbars.addWidget(self.sketch_ribbon)
        self._toolbars.setFixedHeight(self.model_ribbon.sizeHint().height())
        # At the bottom of the 3D view (the left column, wider than this
        # panel), where the Spindle / Feed / Main panel is in other sections;
        # it goes with this panel.
        plugin.place_toolbar(self._toolbars)
        self.destroyed.connect(self._toolbars.deleteLater)

        self._message = QLabel()
        self._message.setWordWrap(True)
        self._message.setStyleSheet(f"color: {ACCENT}; font-size: 13px;")
        root.addWidget(self._message)

        # The sketch's options, a feature's values (Extrude, Fillet,
        # Chamfer, with their preview) and a dimension's value: in the 3D
        # view's floating panel (sketch_panel.py). Here: the part's
        # figures under the Browser.
        self._info = QLabel()
        self._info.setWordWrap(True)
        self._info.setStyleSheet(
            f"color: {TEXT_COLOR}; background-color: {PANEL_BG}; border: 1px solid {BORDER};"
            " border-radius: 6px; padding: 10px; font-size: 13px;")
        root.addWidget(self._info)

        plugin.session.built.connect(self._on_built)
        events = getattr(plugin, "events", None)
        if events is not None and hasattr(events, "userDataFocusRequested"):
            events.userDataFocusRequested.connect(self._on_user_data_focus)
        if events is not None and hasattr(events, "nodesShown"):
            events.nodesShown.connect(self._on_nodes_shown)
        plugin.context.design.designChanged.connect(self._on_design_changed)
        self._sketcher.changed.connect(self.refresh)
        self._sketcher.message.connect(self._on_message)
        self._edges.changed.connect(self.refresh)
        self._edges.message.connect(self._on_message)
        self._extrude.message.connect(self._on_message)
        self._extrude.changed.connect(self.refresh)
        self._planes = getattr(plugin, "plane_tool", None)
        if self._planes is not None:
            self._planes.message.connect(self._on_message)
            self._planes.changed.connect(self.refresh)
        self._last_result = None
        self.refresh()

    def _group_menu(self, ribbon, title, kinds, tip, exclusive=False):
        """Group `title`'s name made the button of a menu of `kinds`
        ((key, text, icon, ready)); its actions by key."""
        group, label = ribbon.group_labels[title]
        button = QToolButton()
        button.setText(f"{title} ▾")
        button.setStyleSheet(_GROUP_MENU)
        button.setPopupMode(QToolButton.InstantPopup)
        button.setToolTip(tip)
        group.replaceWidget(label, button, Qt.FindDirectChildrenOnly)
        group.setAlignment(button, Qt.AlignHCenter)
        label.hide()
        label.setParent(None)           # out of the ribbon now, freed later
        label.deleteLater()
        ribbon.group_labels[title] = (group, button)
        menu = QMenu(button)
        menu.setStyleSheet(MENU_STYLE)
        menu.setToolTipsVisible(True)
        choice = QActionGroup(menu) if exclusive else None
        actions = {}
        for key, text, icon_name, ready in kinds:
            action = QAction(_icon(icon_name) if icon_name else QIcon(), text if ready else f"{text}  (Soon)", menu)
            action.setEnabled(ready)
            action.setProperty("tool", key)
            if choice is not None:
                action.setCheckable(True)
                choice.addAction(action)
            if not ready:
                action.setToolTip(_SOON)
            action.triggered.connect(self._on_menu_tool)
            menu.addAction(action)
            actions[key] = action
        button.setMenu(menu)
        return button, actions

    def _sketch_menu(self, ribbon):
        """New Sketch: a tap starts a sketch; "Sketch ▾" under it opens
        the kinds (Sketch, 3D Sketch)."""
        self.sketch_menu_button, self.sketch_actions = self._group_menu(
            ribbon, "Sketch", SKETCH_KINDS, "What to sketch: Sketch, 3D Sketch")

    def _workspace_menu(self, ribbon):
        """The Workspace group: its big button shows the workspace in use
        and, like "Workspace ▾" under it, opens the choice."""
        self.workspace_menu_button, self.workspace_actions = self._group_menu(
            ribbon, "Workspace", WORKSPACES, "How the part is made: Design, Nodes, Drawing", exclusive=True)
        self.workspace_actions["node"].setToolTip(
            "Nodes (experimental): make the part with a graph of nodes "
            "(Plane → Sketch → Rectangle → Extrude), numbers wired into sizes")
        self.workspace_actions["design"].setToolTip("The 3D tools: sketches, extrudes, fillets…")
        big = ribbon.buttons["workspace"]
        big.setMenu(self.workspace_menu_button.menu())
        big.setPopupMode(QToolButton.InstantPopup)
        big.setStyleSheet(_TOOL + "QToolButton::menu-indicator { width: 0px; image: none; }")
        big.setToolTip("Workspace: how the part is made (Design, Nodes, Drawing)")

    def _on_menu_tool(self, *_args):
        self._on_model_tool(self.sender().property("tool"))

    # -- toolbar actions ----------------------------------------------------------

    def _on_model_tool(self, key):
        # One tool at a time: a sketch, an extrude, picking edges or an edit.
        if key != self._edges.kind:
            self._edges.cancel()
        if key != "extrude":
            self._extrude.cancel()
        if key != "offset_plane" and self._planes is not None:
            self._planes.cancel()
        if key == "new_sketch":
            self._sketcher.new_sketch()
        elif key in ("design", "node"):
            self._plugin.show_nodes(key == "node")
            self.refresh()
        elif key in ("fillet", "chamfer"):
            if self._edges.kind == key:     # the checked tool tapped again: leave it
                self._edges.cancel()
            else:
                self._edges.start(key)      # its values: in the 3D view's panel
            self.refresh()
        elif key == "extrude":
            # Its values show in the 3D view's floating panel.
            self._extrude.open_new()
            self.refresh()
        elif key == "offset_plane" and self._planes is not None:
            if self._planes.active and self._planes.editing is None:
                self._planes.cancel()       # the checked tool tapped again: leave it
            else:
                self._planes.open_new()
            self.refresh()

    def _on_sketch_tool(self, key):
        self._sketcher.set_tool({"rectangle": "rectangle"}.get(key, key))

    def start_sketch(self):
        self._sketcher.new_sketch()

    def finish_sketch(self):
        # The sketch waits for Extrude in the toolbar (or another sketch):
        # the Extrude values open only when asked for.
        self._sketcher.finish_sketch()

    def sketching(self):
        return self._sketcher.state in ("picking", "sketching")

    def _on_message(self, text):
        self._message.setStyleSheet(f"color: {ACCENT}; font-size: 13px;")
        self._message.setText(text)

    def _error(self, text):
        self._message.setStyleSheet(f"color: {STATUS_HIGH}; font-size: 13px;")
        self._message.setText(text)

    def _on_user_data_focus(self, pin):
        self.show_tab("user_data")
        self.user_data.focus(pin)

    def show_tab(self, key):
        """The Browser ("browser"), User Data ("user_data") or Claude
        ("claude") tab."""
        pages = {"browser": self.browser, "user_data": self.user_data, "claude": self.chat}
        if pages.get(key) is not None:
            self._pages.setCurrentWidget(pages[key])

    # -- editing a feature (a double tap in the Browser) ---------------------------------

    def edit_feature(self, index):
        """Edit feature `index` (a double tap in the Browser): its values,
        with Delete, in the 3D view's floating panel, previewed."""
        model3d = (self._plugin.context.design.current() or {}).get("model3d", [])
        if not 0 <= index < len(model3d):
            return
        feature = model3d[index]
        if bool(getattr(self._plugin, "graph_feature", lambda _i: False)(index)):
            self._on_message(_NODES_TIP)
            return
        if self._sketcher.state in ("picking", "sketching"):
            self._sketcher.cancel()
        history = getattr(self._plugin, "history", None)
        if history is not None:
            history.reveal(index)           # after the History marker: shown first
        if feature.get("type") == "plane" and self._planes is not None:
            self._edges.cancel()
            self._extrude.cancel()
            self._planes.edit(index)
        elif feature.get("type") == "extrude":
            self._edges.cancel()
            if self._planes is not None:
                self._planes.cancel()
            self._extrude.edit(index)
        elif feature.get("type") in ("fillet", "chamfer"):
            self._extrude.cancel()
            if self._planes is not None:
                self._planes.cancel()
            self._edges.edit(index)
        self.refresh()

    # -- refresh ------------------------------------------------------------------------

    def refresh(self):
        state = self._sketcher.state
        sketching = state in ("picking", "sketching")
        if shiboken6.isValid(self._toolbars):   # gone with the 3D view
            self._toolbars.setCurrentWidget(self.sketch_ribbon if sketching else self.model_ribbon)
        for key, button in self.sketch_ribbon.buttons.items():
            if button.isCheckable():
                button.setChecked(key == self._sketcher.tool)
        nodes = bool(getattr(self._plugin, "nodes_shown", False))
        self.workspace_actions["node" if nodes else "design"].setChecked(True)
        self.model_ribbon.buttons["workspace"].setText("Nodes" if nodes else "Design")
        self.model_ribbon.set_icon("workspace", "node" if nodes else "design")
        self.model_ribbon.buttons["extrude"].setChecked(self._extrude.active)
        self.model_ribbon.buttons["offset_plane"].setChecked(self._planes is not None and self._planes.active)
        for key in ("fillet", "chamfer"):
            self.model_ribbon.buttons[key].setChecked(key == self._edges.kind)
        self._show_figures()

    def _on_design_changed(self, _design):
        self.refresh()

    def _on_nodes_shown(self, _on):
        self.refresh()

    # -- figures -------------------------------------------------------------------------

    def _on_built(self, result):
        if result.points is not None:
            self._last_result = result
            self._show_figures()

    def _show_figures(self):
        result = self._last_result
        design = self._plugin.context.design.current()
        lines = []
        if design is not None and design.get("base3d", "design") == "empty":
            lines.append(f"<b>{design.get('name', 'part')}</b> · starts empty")
        elif design is not None:
            plate = design["plate"]
            lines.append(f"<b>{design.get('name', 'part')}</b> · plate {plate['width']:g} × "
                         f"{plate['depth']:g} × {plate['thickness']:g} mm · "
                         f"{len(design.get('features', []))} 2D features")
        if result is not None:
            if result.volume is not None:
                lines.append(f"Volume {result.volume / 1000:.1f} cm³")
            lines.append(f"{len(result.triangles):,} triangles · model {result.timings.get('build_s', 0):.2f} s")
        self._info.setText("<br>".join(lines) or "No part yet: draw one in 2D.")


def _entity_values(e):
    kind = e["kind"]
    if kind in ("line", "rect"):
        (u1, v1), (u2, v2) = e["p1"], e["p2"]
        return {"u1": u1, "v1": v1, "u2": u2, "v2": v2, "w": abs(u2 - u1), "h": abs(v2 - v1)}
    if kind == "circle":
        return {"cu": e["c"][0], "cv": e["c"][1], "d": e["r"] * 2}
    if kind == "spline":
        return {}
    return {"cu": e["c"][0], "cv": e["c"][1], "r": e["r"], "a0": e["a0"], "a1": e["a1"]}

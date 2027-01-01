# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL node canvas (left column while the HAL section is open): every
HAL component as a node card, its input pins on the left and outputs on
the right, each signal a wire from the pin that writes it to the pins
that read it, coloured by HAL type (theme.HAL_TYPE_COLORS). A wire
leaves a pin with a short level stub, runs straight and bends with a
small round (as node editors in 3D programs draw them); a wire that
runs backwards (to an input left of its output) loops round both nodes
rather than crossing behind them. A signal may
have rerouters: points its wire passes through, the last one the
junction it fans out from to its readers; drag one to steer the wire,
drop a new wire on one to join that signal.

Touch-first, as the Zones map: a drag from a pin to another pin connects
them; a drag up or down on a pin's name moves the pin in its column (to
uncross wires; the pin menu has Move Up / Down too); a drag on a node's
card moves it, on empty space pans; a tap
selects a node, a pin or a wire; Ctrl / Shift + tap adds a node to the
selection, and a box dragged with Select on (or Shift + drag) selects
the nodes in it; dragging a selected node moves them all. Ctrl+G puts
the selected nodes in a group (a titled, coloured frame: dragging its
title moves the nodes in it); Groups arranges the whole graph in groups
by family (EtherCAT, drives, motion, logic...), and Ungroup (the
same button while there are groups) removes them all. The wheel, a pinch or the + / − buttons
zoom; Fit shows everything; Arrange lays the nodes out again by signal
flow. The background is a grid (_GRID scene px, a stronger line every
_GRID_MAJOR), hidden with the Grid toggle; with Snap on, a dragged node, note, group or rerouter
lands on it, so cards line up and wires run straight. A right click, or a finger held still (_LONG_PRESS_MS), opens the
menu of the thing under it, on empty space the Add menu (search,
Nodes Commander, Add Input / Output by type, Add Component by category,
New Empty Group, New Note).

A node may be split into two cards, its inputs and its outputs (node
menu Split inputs / outputs; with the Split toggle on, Arrange splits
the nodes caught in loops so that every wire runs left to right). The
geometry, positions and multi-selection are by card
(hal_graph.card_node gives a card's node); the selection the page sees
is always the node.

A node may have instances: more whole cards of it (node menu Make an
instance; with the Instances toggle on, Groups gives a node wired to
other groups an instance in each of them). Every wire is drawn to the
nearest copy of its pins, so a far node's wires end on its instance
close by. Instance cards have an orange title bar; selecting a node shows
all its cards selected.

Each pin's dot is a circle in its HAL type's colour, filled when wired.
A tap on a pin (its dot or its name) selects it: its row shows a band in
the selection colour. Right-click a pin › Hide pin takes an unused pin
off the card; Show hidden pins (pin or node menu) brings them back.

Each card's title has an icon for its family (node_icon_key) and a ≡
button that opens the node's Pins… list (show or hide its pins; the
page does it, actionRequested "choose_pins"); pins the layout hides
(hidden_pins) aren't drawn while they are unused. The selected node's
details show in a box at the bottom left, and a map of the whole graph
(the part in view framed) at the bottom right: tap or drag on it to
move the view (the Map toggle hides it).

Double-tap a wire or its name to rename its signal. Drop pins dragged
from the HAL tree to put their node where they are dropped.

The canvas never edits HAL itself: it asks (connectRequested,
actionRequested, add...Requested) and the HAL page edits the document
and gives the new graph back (set_graph). Node positions, notes and
groups are the layout, saved by the page when layoutChanged fires.
"""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from .. import hal_catalog, hal_graph
from ..theme import HAL_TYPE_COLORS, HAL_UNKNOWN_TYPE_COLOR, MENU_STYLE, PANEL_BG
# The generic canvas; its constants and icons, under the names the HAL page,
# the HAL tree and the tests have always used.
from .node_canvas import (  # noqa: F401
    _FLOW_S,
    _GRID,
    _ROW_H,
    _TITLE_H,
    NodeCanvas,
    menu_icon,
    node_icon,
)


def type_color(kind):
    return QColor(HAL_TYPE_COLORS.get(kind, HAL_UNKNOWN_TYPE_COLOR))


def type_marker_path(kind, centre, r):
    """The pin's outline, `r` its radius, round `centre`: a circle for
    every type (the type shows by its colour)."""
    path = QPainterPath()
    path.addEllipse(centre, r, r)
    return path


def draw_type_marker(painter, kind, centre, r, filled, back, pen):
    """A pin's dot: filled in its type's colour when wired, else hollow
    (`back` inside)."""
    painter.setPen(pen)
    painter.setBrush(type_color(kind) if filled else QColor(back))
    painter.drawPath(type_marker_path(kind, centre, r))


def node_icon_key(node):
    """The icon a node's title shows: an app icon (by name) for the parts
    that have one, else a drawn glyph for its family."""
    first = node.name.split(".")[0]
    if node.kind == "input":
        return "glyph:input"
    if node.kind == "output":
        return "glyph:output"
    if "estop" in node.name:
        return "estop.svg"
    if first == "spindle" or "spindle" in node.name:
        return "spindle_fwd.svg"
    if "probe" in node.name:
        return "probe.svg"
    if "tool-sensor" in node.name or "tls" in node.name:
        return "tls.svg"
    if first == "iocontrol" or "drawbar" in node.name or "clamp" in node.name:
        return "atc.svg"
    key, _title = hal_graph.node_family(node)
    return "glyph:" + key


def type_icon(kind, size=16):
    """The Add menus' icon: an arrow into a pin of the type's shape and
    colour."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    color = type_color(kind)
    p.setPen(QPen(color, 1.6))
    p.drawLine(QPointF(1, size / 2), QPointF(size - 9, size / 2))
    p.drawLine(QPointF(size - 12, size / 2 - 3), QPointF(size - 9, size / 2))
    p.drawLine(QPointF(size - 12, size / 2 + 3), QPointF(size - 9, size / 2))
    draw_type_marker(p, kind, QPointF(size - 4.5, size / 2), 3.4, True, PANEL_BG, Qt.NoPen)
    p.end()
    return QIcon(pix)


def component_type(comp):
    """The type a component's icon shows: its first output's."""
    for _name, kind, direction in hal_catalog.COMPONENTS[comp][2]:
        if direction == "out":
            return kind
    return None


class HalNodeCanvas(NodeCanvas):
    """The HAL section's canvas: HAL types' colours, the component
    catalog in the Add and wire-drop menus, HAL value checks, Monitors and
    Lamps, and drops from the HAL tree and the Graph tab's library."""

    TYPE_COLORS = HAL_TYPE_COLORS
    UNKNOWN_TYPE_COLOR = HAL_UNKNOWN_TYPE_COLOR
    MONITORS = True

    def node_icon_key(self, node):
        return node_icon_key(node)

    def node_family(self, node):
        return hal_graph.node_family(node)

    def node_description(self, node):
        if node.comp:
            return f"{node.comp}: {hal_catalog.COMPONENTS[node.comp][1]}"
        if node.kind == "comp":
            return "LinuxCNC or a driver"
        return "Input (a signal with a value)" if node.kind == "input" else "Output (a signal)"

    def check_value(self, kind, text):
        return hal_graph.check_value(kind, text)

    def empty_layout(self):
        return hal_graph.clean_layout({})

    def _wire_drop_entries(self, menu, pin, want, node_x, node_y):
        """An Output / Input of the pin's type, then the components by
        category, each with the pin it lands on."""
        pin_name = pin.name
        kind = "output" if want == hal_catalog.IN else "input"
        label = "Output" if kind == "output" else "Input"
        types = [pin.type] if pin.type in hal_graph.NODE_TYPES else list(hal_graph.NODE_TYPES)
        for hal_type in types:
            act = menu.addAction(type_icon(hal_type), f"{label} ({hal_type})",
                                 lambda t=hal_type: self.addWiredRequested.emit(pin_name, kind, t, node_x, node_y))
            act.setToolTip(f"A new {label} node: a signal of type {hal_type}")
        menu.addSeparator()
        for category in hal_catalog.CATEGORIES:
            fits = [(comp, entry, hal_catalog.landing_pin(comp, pin.type, want))
                    for comp, entry in hal_catalog.COMPONENTS.items() if entry[0] == category]
            fits = [f for f in fits if f[2] is not None]
            if not fits:
                continue                   # nothing there takes this pin's type
            sub = menu.addMenu(category)
            sub.setStyleSheet(MENU_STYLE)
            sub.setToolTipsVisible(True)
            for comp, entry, short in fits:
                act = sub.addAction(type_icon(component_type(comp)), f"{comp}  ·  {short}",
                                    lambda c=comp: self.addWiredRequested.emit(pin_name, "comp", c, node_x, node_y))
                act.setToolTip(f"{entry[1]}\nWired to its {short} pin")

    def _add_menu_entries(self, menu, x, y):
        normal = [menu.addSeparator(),
                  menu.addAction(menu_icon("zoom.svg"), "Nodes Commander…",
                                 lambda: self.commanderRequested.emit(x, y)),
                  menu.addSeparator()]
        for kind, label in (("input", "Add Input"), ("output", "Add Output")):
            sub = menu.addMenu(menu_icon(f"glyph:{kind}"), label)
            sub.setStyleSheet(MENU_STYLE)
            sub.addSection(f"Add New {kind.title()}")
            for hal_type in hal_graph.NODE_TYPES:
                act = sub.addAction(type_icon(hal_type), hal_type,
                                    lambda k=kind, t=hal_type: self.addSignalNodeRequested.emit(k, t, x, y))
                if self._command_hint is not None:
                    act.setToolTip("halcmd:\n" + hal_graph.hal_command(self._graph, "add_signal_node", "",
                                                                        hal_type))
            sub.setToolTipsVisible(self._command_hint is not None)
            normal.append(sub.menuAction())
        components = menu.addMenu(menu_icon("nav_hal.svg"), "Add Component")
        components.setStyleSheet(MENU_STYLE)
        for category in hal_catalog.CATEGORIES:
            sub = components.addMenu(category)
            sub.setStyleSheet(MENU_STYLE)
            for comp, entry in hal_catalog.COMPONENTS.items():
                if entry[0] == category:
                    act = sub.addAction(type_icon(component_type(comp)), comp,
                                        lambda c=comp: self.addComponentRequested.emit(c, x, y))
                    act.setToolTip(entry[1] + ("\n\nhalcmd:\n" + self._command_hint("add_component", comp)
                                               if self._command_hint is not None else ""))
            sub.setToolTipsVisible(True)
        normal.append(components.menuAction())
        return normal

    def _search_entries(self, menu, text, x, y):
        results = []
        for kind in ("input", "output"):
            for hal_type in hal_graph.NODE_TYPES:
                label = f"{kind.title()} {hal_type}"
                if all(w in label.lower() for w in text.lower().split()):
                    act = QAction(type_icon(hal_type), label, menu)
                    act.triggered.connect(lambda _c=False, k=kind, t=hal_type:
                                          self.addSignalNodeRequested.emit(k, t, x, y))
                    results.append(act)
        for comp in hal_catalog.search(text):
            entry = hal_catalog.COMPONENTS[comp]
            act = QAction(type_icon(component_type(comp)), f"{comp}    {entry[0]} · {entry[1]}", menu)
            act.triggered.connect(lambda _c=False, c=comp: self.addComponentRequested.emit(c, x, y))
            results.append(act)
        return results

    # -- drops from the HAL tree --------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(hal_graph.PINS_MIME) or event.mimeData().hasFormat(hal_graph.NODE_MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(hal_graph.PINS_MIME) or event.mimeData().hasFormat(hal_graph.NODE_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event):
        data = event.mimeData()
        if data.hasFormat(hal_graph.NODE_MIME):
            # A node dragged from the Graph tab's library: added where dropped.
            node = hal_graph.decode_dropped_node(data.data(hal_graph.NODE_MIME).data())
            if node is not None:
                event.acceptProposedAction()
                scene = self._to_scene(event.position())
                self.nodeDropped.emit(node[0], node[1], scene.x(), scene.y())
            return
        if not data.hasFormat(hal_graph.PINS_MIME):
            return
        names = hal_graph.decode_dropped_pins(data.data(hal_graph.PINS_MIME).data())
        if names:
            event.acceptProposedAction()
            scene = self._to_scene(event.position())
            self.pinsDropped.emit(names, scene.x(), scene.y())

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Nodes view (experimental): the part as a node graph, in place of
the 3D view while the corner tools' Nodes button is on.

The canvas is the generic node canvas (cnc_ui/widgets/node_canvas.py)
with the design's port types, catalog and checks (DesignNodeCanvas).
NodesEditor turns its requests (connect, values, add, remove) into edits
of design_nodes.DesignNodes, then saves the part: the graph as the first
3D feature ({"type": "nodes"}) and the features it compiles to after it,
in one set_model3d (one Undo step; the kernel builds the features, its
worker skips the graph). The graph owns its features: they change only
with nodes. The 3D tools can add features after them (sketch on a face
of the node-made part, extrude, fillet...): the entry's "count" says how
many features are the graph's, the rest are kept as they are when the
graph compiles again. A part made with the 3D tools alone can't be
turned into nodes.

When the graph can't be worked out (an input not wired yet, a value out
of range) it is saved anyway with the features it last compiled to, and
the reason shows under the canvas: wiring a graph takes several edits.

Claude (the Claude tab beside Browser, chat_panel.py) changes the graph
through the part, as Undo does: this view follows it (reload).
"""

from pathlib import Path

import shiboken6

from PySide6.QtCore import QPoint, QSize, Signal
from PySide6.QtGui import QAction, QColor, QIcon
from PySide6.QtWidgets import QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from cnc_ui.theme import (ACCENT, BORDER, DESIGN_PORT_COLORS, MENU_STYLE, PANEL_BG, QUIT_BUTTON_BG,
                          QUIT_BUTTON_TEXT, STATUS_HIGH, TEXT_MUTED, TOGGLE_STYLE)
from cnc_ui.widgets.icons import icon as app_icon
from cnc_ui.widgets.node_canvas import NodeCanvas, menu_icon, node_icon

from . import design_nodes as dn
from . import sketch as sk
from . import sketch_ops as so
from . import user_data as ud
from .sketcher import _polyline, dashed, sketch_outlines
from .user_data_menu import ControlMenu, color_of, value_text

NODES_TYPE = "nodes"            # the model3d entry holding the graph
_ICONS = Path(__file__).resolve().parent / "icons"
# A node type's icon on its card: the same as the tree's for what it makes.
_NODE_ICONS = {"plane_xy": "plane.svg", "plane_xz": "plane.svg", "plane_yz": "plane.svg",
               "offset_plane": "offset_plane.svg", "sketch": "new_sketch.svg", "rectangle": "rectangle.svg",
               "circle": "circle.svg", "extrude": "extrude.svg", "part": "body.svg",
               "sketch_fillet": "sketch_fillet.svg", "sketch_chamfer": "sketch_chamfer.svg",
               "fillet": "fillet.svg", "chamfer": "chamfer.svg",
               "corner_selection": "select.svg", "edge_selection": "select.svg",
               "construction": "project.svg", "merge_sketches": "merge_sketches.svg",
               "combine_bodies": "combine_bodies.svg"}
_MAX_POSITIONS = dn.MAX_NODES
_SEARCH_RESULTS = 14
# The glyph a category's cards show (node_canvas._draw_glyph).
# The Add menu's categories: a node they make, as the Browser draws it.
_CATEGORY_ICONS = {"Planes": "plane.svg", "Sketch": "new_sketch.svg", "Selection": "select.svg",
                   "Features": "extrude.svg", "Output": "body.svg"}
_GLYPHS = {"Values": "input", "Math": "math", "Output": "output", "Planes": "motion", "Sketch": "ui",
           "Features": "drives"}


def graph_entry(model3d):
    """The graph entry of a part's 3D features, or None."""
    for feature in model3d or ():
        if isinstance(feature, dict) and feature.get("type") == NODES_TYPE:
            return feature
    return None


def hand_made(model3d):
    """True when the part has features made with the 3D tools (no graph)."""
    return graph_entry(model3d) is None and any(isinstance(f, dict) for f in model3d or ())


def sketch_drawing(sketch):
    """(lines, fills, guides, dots) in world coordinates for the 3D view:
    a node's sketch {"plane", "entities"} (design_nodes.sketch_of): its
    shapes, their closed profiles, its construction guides cut into dots
    and the guides' points (where a Construction node's copies go);
    ([], [], [], []) for None or one that can't be drawn."""
    if not isinstance(sketch, dict):
        return [], [], [], []
    try:
        entities = sketch.get("entities", [])
        drawn = sk.Sketch(sketch["plane"], entities)
        shapes = [e for e in entities if not e.get("construction")]
        guides = [e for e in entities if e.get("construction")]
        lines = sketch_outlines({"plane": sketch["plane"], "sketch": shapes})
        fills = [([sk.to_world(drawn.plane, p, 0.03) for p in ring], hole) for ring, hole in sk.fill_rings(drawn)]
        guide_lines, dots = [], []
        if guides:
            outlines = [[tuple(p[:2]) for p in _polyline(e)] for e in guides]
            xs = [p[0] for line in outlines for p in line]
            ys = [p[1] for line in outlines for p in line]
            span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
            # Dots, not dashes: short marks with wider gaps, sized to the
            # sketch (seen in perspective: no pixel scale), apart from the
            # solid blue shapes.
            dot = span / 120
            guide_lines = [[sk.to_world(drawn.plane, p, 0.04) for p in piece]
                           for line in outlines for piece in dashed(line, dot, dot * 1.6)]
            try:
                dots = [sk.to_world(drawn.plane, p, 0.05) for p in dn.guide_points(guides, "all")]
            except dn.NodeError:
                dots = []
    except (KeyError, TypeError, ValueError):
        return [], [], [], []
    return lines, fills, guide_lines, dots


def node_sketch_drawing(doc, selected=None):
    """(lines, fills, guides, dots) the 3D view draws for the graph: the
    sketches whose node's eye is on, and the selected node's (Sketch, a
    shape, Extrude)."""
    outputs = dn.node_outputs(doc)
    out = ([], [], [], [])
    shown = [n for n in doc.types if doc.eye(n) is True and dn.EYE_DEFAULTS.get(doc.types[n]) is False]
    if selected and selected not in shown:
        shown.append(selected)
    for node in shown:
        for whole, more in zip(out, sketch_drawing(dn.sketch_of(doc, node, outputs))):
            whole += more
    return out


def node_for_feature(model3d, index):
    """The node that made feature `index` of a node-made part (its "node"
    key; before 0.31.0 its name, the node's id), or None."""
    if not from_graph(model3d, index) or graph_entry(model3d) is model3d[index]:
        return None
    feature = model3d[index]
    name = feature.get("node", feature.get("name"))
    nodes = {n.get("id") for n in (graph_entry(model3d).get("graph") or {}).get("nodes", []) if isinstance(n, dict)}
    return name if isinstance(name, str) and name in nodes else None


def node_label(model3d, node):
    """The name node `node` has in the part's saved graph (its label, else
    its id); None when the part has no such node."""
    entry = graph_entry(model3d)
    nodes = (entry.get("graph") or {}).get("nodes", []) if entry is not None else []
    for item in nodes if isinstance(nodes, list) else []:
        if isinstance(item, dict) and item.get("id") == node:
            label = item.get("label")
            return label if isinstance(label, str) and label.strip() else node
    return None


def node_numbers(doc, selected, node_edges, outputs=None):
    """(edges, corners) the 3D view's Numbers show for node `selected`:
    a Fillet / Chamfer's input edges [(point, "n")] from the last build
    (node_edges; None for any other node: the part's own edges), and the
    corners [(point, "n")] of the sketch a sketch node takes (Sketch
    Fillet / Chamfer) or makes, numbered as pick_corners numbers them."""
    if not selected or selected not in doc.types:
        return None, []
    node_type = doc.types[selected]
    edges = None
    if node_type in ("fillet", "chamfer") and selected in node_edges:
        edges = [(point, str(n)) for n, point in enumerate(node_edges[selected], 1)]
    outputs = dn.node_outputs(doc) if outputs is None else outputs
    if node_type in ("sketch_fillet", "sketch_chamfer"):
        link = doc.links.get(f"{selected}.sketch")
        sketch = outputs.get(link) if link else None
    else:
        sketch = dn.sketch_of(doc, selected, outputs)
    corners = []
    if isinstance(sketch, dict):
        try:
            drawn = sk.Sketch(sketch["plane"], sketch.get("entities", []))
            corners = [(tuple(sk.to_world(drawn.plane, p, 0.03)), str(n))
                       for n, (p, _shape) in enumerate(so.corners(drawn), 1)]
        except (KeyError, TypeError, ValueError):
            corners = []
    return edges, corners


def draw_part_sketches(plugin, view):
    """The node sketches with their eye on, in the 3D view, while the Nodes
    view isn't open (it draws them itself, with the selected node's)."""
    if view is None or not hasattr(view, "set_node_sketch"):
        return
    try:
        doc, _positions = load_graph((plugin.context.design.current() or {}).get("model3d"))
    except dn.NodeError:
        view.set_node_sketch([], [], [], [])
        return
    view.set_node_sketch(*node_sketch_drawing(doc))
    if hasattr(view, "set_node_numbers"):
        view.set_node_numbers(None, [])         # no node selected: the part's own edges


def sketch_node_for(doc, node_id):
    """The Sketch node a feature node's sketch starts from (back along its
    sketch wires: Extrude ← Circle ← Rectangle ← Sketch), else the node."""
    seen = set()
    current = node_id
    while current in doc.types and current not in seen:
        seen.add(current)
        if doc.types[current] == "sketch":
            return current
        spec = dn.CATALOG[doc.types[current]]
        feed = next((doc.links.get(pin) or (doc.multi.get(pin) or [None])[0]
                     for pin in (f"{current}.{p.name}" for p in spec.inputs if p.type == "sketch")), None)
        if feed is None:
            break
        current = feed.split(".", 1)[0]
    return node_id


def edit_graph(plugin, change):
    """Change a node-made part without the Nodes view (the User Data
    panel): `change(doc, controls)` edits the graph and returns the new
    controls (or None to keep them); the part is compiled and saved as
    the Nodes view saves it, one Undo step. Returns the compile error
    ("" when the part was built); NodeError / UserDataError when the
    change is refused, ValueError when the design refuses the part."""
    model3d = list((plugin.context.design.current() or {}).get("model3d") or [])
    entry = graph_entry(model3d)
    if entry is None:
        raise dn.NodeError("This part isn't made with nodes.")
    doc, positions = load_graph(model3d)
    controls = load_user_data(model3d, doc)
    new_controls = change(doc, controls)
    previous, added = split_part(model3d)
    new, error = part_model3d(doc, positions, previous, added,
                              controls if new_controls is None else new_controls)
    plugin.context.design.set_model3d(new)
    return error


def graph_span(model3d):
    """(first, end): the indices of the features the graph compiled to
    (model3d[first:end]); the features after them were added with the 3D
    tools on the node-made part (a sketch on one of its faces...). An
    entry without its count (plugin 0.27.0) owns every feature after it.
    (0, 0) without a graph."""
    model3d = list(model3d or ())
    entry = graph_entry(model3d)
    if entry is None:
        return 0, 0
    first = model3d.index(entry) + 1
    rest = len(model3d) - first
    count = entry.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or not 0 <= count <= rest:
        count = rest
    return first, first + count


def from_graph(model3d, index):
    """True when feature `index` is the graph's (changed only with nodes)."""
    first, end = graph_span(model3d)
    entry = graph_entry(model3d)
    return entry is not None and (first <= index < end or model3d[index] is entry)


def split_part(model3d):
    """(graph features, added features) of a node-made part."""
    model3d = list(model3d or ())
    first, end = graph_span(model3d)
    if graph_entry(model3d) is None:
        return [], [f for f in model3d if isinstance(f, dict)]
    return model3d[first:end], model3d[end:]


def load_graph(model3d):
    """(DesignNodes, positions) saved in the part's 3D features; an empty
    graph when there is none. NodeError for a saved graph that doesn't
    check out."""
    entry = graph_entry(model3d)
    if entry is None:
        return dn.DesignNodes(), {}
    doc = dn.DesignNodes.from_dict(entry.get("graph"))
    saved = ud.load_controls(entry.get("user_data"), doc)
    positions = {}
    raw = entry.get("positions", {})
    if isinstance(raw, dict):
        for name, xy in list(raw.items())[:_MAX_POSITIONS]:
            if name in doc.types and isinstance(xy, list) and len(xy) == 2 \
                    and all(isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e6 for v in xy):
                positions[name] = [float(xy[0]), float(xy[1])]
    ud.adopt(doc, saved, positions)     # a part saved before 0.63.0: a card for each number
    return doc, positions


def load_user_data(model3d, doc):
    """The User Data controls saved with the graph that still fit `doc`
    (load_graph's, where each number has its card)."""
    entry = graph_entry(model3d)
    if entry is None or not entry.get("user_data"):
        return []
    try:
        saved = dn.DesignNodes.from_dict(entry.get("graph"))
    except dn.NodeError:
        return []
    controls, _made = ud.adopt(saved, ud.load_controls(entry.get("user_data"), saved))
    return ud.load_controls(controls, doc)


def part_model3d(doc, positions, previous, added=(), user_data=()):
    """(model3d, error): the graph entry (with its User Data controls), the
    features it compiles to, then the `added` features (made with the 3D
    tools on the part, kept as they are). When the graph can't be
    compiled, the features of the nodes that can (a failing node and the
    nodes after it left out) and the reason: the part always follows the
    graph as it is, never an older one (a removed node stayed in the view
    and the Browser). `previous` is no longer used (kept for callers)."""
    entry = {"type": NODES_TYPE, "graph": doc.to_dict(),
             "positions": {n: [round(x, 1), round(y, 1)] for n, (x, y) in positions.items() if n in doc.types}}
    controls = ud.load_controls(list(user_data), doc)     # a removed node's controls go
    if controls:
        entry["user_data"] = controls
    try:
        features, error = dn.compile_model3d(doc), ""
    except dn.NodeError as exc:
        features, error = dn.working_model3d(doc), str(exc)
    entry["count"] = len(features)
    return [entry] + features + list(added), error


def ask_name(parent, default):
    """A User Data control's name (ask_text), trimmed; None on Cancel."""
    from cnc_ui.widgets.message_dialog import ask_text  # noqa: PLC0415

    def check(text):
        text = text.strip()
        if not text:
            raise ValueError("Type a name.")
        if len(text) > ud.MAX_LABEL:
            raise ValueError(f"At most {ud.MAX_LABEL} characters.")
        return text
    return ask_text(parent, "User Data", "Name shown in the User Data tab", default, validator=check)


class DesignNodeCanvas(NodeCanvas):
    """The node canvas with the design's types: port colours, the catalog
    in the Add and wire-drop menus, values checked by the catalog; no
    status dot or wire names, an eye in place of ≡ (set_eyes), a double
    tap on a title renames the node."""

    TYPE_COLORS = DESIGN_PORT_COLORS
    STATUS_DOT = False
    WIRE_LABELS = False
    RENAME_NODES = True
    # The graph sits under the 3D view, often short: no map or details box
    # over it until View ▾ asks for them.
    MAP_SHOWN = False
    DETAILS_SHOWN = False

    def __init__(self, parent=None):
        self._eyes = {}                 # {node: shown} for the nodes with an eye
        # (pin) -> [(control's input, its name)] another input's value can
        # come from (set by NodesEditor: the canvas doesn't hold User Data).
        self.user_data_sources = lambda _pin: []
        # {node: (text, its value's pin, colour, tag)}: the Number nodes that
        # are User Data cards; {wire's signal: colour}: the wires out of them.
        self._data_cards = {}
        super().__init__(parent)

    def set_data_cards(self, cards):
        """The User Data cards: no value input on the left, "Width = 120"
        in its place, a ⋮ menu in the title, its colour on the card and on
        its wires (before set_graph, which measures the cards)."""
        self._data_cards = dict(cards)
        self.update()

    def node_text(self, node):
        card = self._data_cards.get(node.name)
        return card[:2] if card else None

    def node_color(self, node):
        card = self._data_cards.get(node.name)
        return QColor(card[2]) if card else super().node_color(node)

    def node_tag(self, node):
        card = self._data_cards.get(node.name)
        return card[3] if card else super().node_tag(node)

    def wire_color(self, signal):
        card = self._data_cards.get(signal.name.split(".", 1)[0])
        return QColor(card[2]) if card else super().wire_color(signal)

    def pin_color(self, pin):
        if pin.dir != "out" and pin.name in self._pin_marks:
            return QColor(self._pin_marks[pin.name][1])
        card = self._data_cards.get(pin.node)
        return QColor(card[2]) if card else super().pin_color(pin)

    def _sides(self, node):
        left, right = super()._sides(node)
        return ([], right) if node.name in self._data_cards else (left, right)

    def header_button_corner(self, name):
        """Where a menu opened from card `name`'s title button goes (its
        bottom right, on the screen)."""
        corner = self._to_px(self._menu_button(name).bottomRight())
        return self.mapToGlobal(QPoint(round(corner.x()), round(corner.y()) + 2))

    def set_eyes(self, eyes):
        self._eyes = dict(eyes)
        self.update()

    def header_button(self, node):
        if node.name in self._data_cards:
            return "more"
        shown = self._eyes.get(node.name)
        if shown is None:
            return None
        return f"file:{_ICONS / ('eye.svg' if shown else 'eye_off.svg')}"

    def _spec(self, node):
        return dn.CATALOG.get(node.comp)

    def node_family(self, node):
        spec = self._spec(node)
        return (spec.category.lower(), spec.category) if spec else super().node_family(node)

    def node_icon_key(self, node):
        if node.name in self._data_cards:
            return "glyph:sliders"      # apart from a plain Number's arrow
        return self._type_icon_key(node.comp)

    @staticmethod
    def _type_icon_key(node_type):
        # The Browser's icons (Extrude, Sketch, Rectangle...) where a node
        # makes the same thing; the category's glyph for values and maths.
        name = _NODE_ICONS.get(node_type)
        if name is not None and (_ICONS / name).is_file():
            return f"file:{_ICONS / name}"
        spec = dn.CATALOG.get(node_type)
        return "glyph:" + _GLYPHS.get(spec.category if spec else "", "logic")

    @staticmethod
    def _category_icon(category):
        """The Add <category> entry's icon: the Browser's icon of what the
        category makes, else its glyph (Values, Math), in the text colour
        (a file icon keeps its own colours)."""
        name = _CATEGORY_ICONS.get(category)
        if name is not None and (_ICONS / name).is_file():
            return menu_icon(f"file:{_ICONS / name}")
        return menu_icon("glyph:" + _GLYPHS.get(category, "logic"))

    def _type_icon(self, node_type):
        """A menu entry's icon for `node_type`: its card's icon, in the
        colour of its main type (its first output, as the card's title)."""
        spec = dn.CATALOG[node_type]
        ports = spec.outputs or spec.inputs
        color = self.type_color(ports[0].type if ports else "").name()
        return QIcon(node_icon(self._type_icon_key(node_type), color))

    def node_description(self, node):
        spec = self._spec(node)
        return f"{spec.title}: {spec.description}" if spec else super().node_description(node)

    def check_value(self, kind, text):
        if kind == "number":
            return str(dn.check_value(dn.Port("value", "number"), text))
        if kind == "option":
            return str(text).strip()          # its choices: checked by the graph
        if kind == "text":
            # A numbers list: tidied ("3, 1-2" → "1-3"), a wrong one refused here.
            return dn.check_value(dn.Port("numbers", "text"), text)
        raise ValueError("This input takes a wire, not a value.")

    def pin_choices(self, pin):
        # An option (corners, edges, operation): picked from its list.
        if pin is None or pin.type != "option" or pin.dir != "in":
            return ()
        node = self._graph.nodes.get(pin.node)
        return dn.options_of(node.comp, pin.short) if node is not None else ()

    def _add_menu_entries(self, menu, x, y):
        normal = [menu.addSeparator()]
        sub = menu.addMenu(menu_icon("glyph:sliders"), "Add User Data")
        sub.setStyleSheet(MENU_STYLE)
        for kind in ud.NUMBER_KINDS:
            sub.addAction(ud.KIND_TITLES[kind],
                          lambda k=kind: self.addComponentRequested.emit(f"user_data:{k}", x, y))
        normal.append(sub.menuAction())
        for category in dn.CATEGORIES:
            sub = menu.addMenu(self._category_icon(category), f"Add {category}")
            sub.setStyleSheet(MENU_STYLE)
            sub.setToolTipsVisible(True)
            for node_type, spec in dn.CATALOG.items():
                if spec.category == category:
                    act = sub.addAction(self._type_icon(node_type), spec.title,
                                        lambda t=node_type: self.addComponentRequested.emit(t, x, y))
                    act.setToolTip(spec.description)
            normal.append(sub.menuAction())
        return normal

    def _search_entries(self, menu, text, x, y):
        words = text.lower().split()
        results = []
        for node_type, spec in dn.CATALOG.items():
            label = f"{spec.title}    {spec.category}"
            if all(w in f"{label} {spec.description}".lower() for w in words):
                act = QAction(self._type_icon(node_type), label, menu)
                act.triggered.connect(lambda _c=False, t=node_type: self.addComponentRequested.emit(t, x, y))
                results.append(act)
        return results[:_SEARCH_RESULTS]

    def _node_menu_entries(self, menu, node):
        if node.name in self._data_cards:
            menu.addAction("User Data menu…", lambda: self.actionRequested.emit("header_button", node.name))
            menu.addSeparator()

    def _user_data_menu(self, menu, pin, at=None):
        """Add to User Data › one entry per control the input can have;
        Use User Data › the values already there this input can take too.
        `at`: where the new card goes (a wire dropped there)."""
        kinds = ud.kinds_for(pin.type) if pin.dir == "in" else ()
        if not kinds:
            return
        sources = self.user_data_sources(pin.name)
        if sources:
            use = QMenu("Use User Data", menu)
            menu.addMenu(use)
            use.setToolTipsVisible(True)
            for source, label in sources:
                act = use.addAction(label, lambda s=source, name=pin.name: self.actionRequested.emit(
                    f"share:{s}", name))
                act.setToolTip(f"{pin.name} takes “{label}” too: one value sets both")
        # Parented to the menu: Qt owns it (not the local name).
        sub = QMenu("Add to User Data", menu)
        menu.addMenu(sub)
        sub.setToolTipsVisible(True)
        for kind in kinds:
            if at is None:
                act = sub.addAction(ud.KIND_TITLES[kind], lambda k=kind, name=pin.name: self.actionRequested.emit(
                    f"user_data:{k}", name))
            else:
                act = sub.addAction(ud.KIND_TITLES[kind], lambda k=kind, name=pin.name: self.addWiredRequested.emit(
                    name, "user_data", k, *at))
            act.setToolTip(f"A {ud.KIND_TITLES[kind].lower()} for {pin.name} in the User Data tab")

    def _pin_menu_entries(self, menu, pin):
        if pin.name in self._pin_marks:
            menu.addAction("Show in User Data", lambda: self.actionRequested.emit("pin_mark", pin.name))
        self._user_data_menu(menu, pin)

    def _wire_drop_entries(self, menu, pin, want, node_x, node_y):
        # A wire dragged from an input: its value can go to User Data.
        if pin.dir == "in" and ud.kinds_for(pin.type):
            self._user_data_menu(menu, pin, (node_x, node_y))
            menu.addSeparator()
        for node_type, spec in dn.CATALOG.items():
            short = landing_port(node_type, pin.type, want)
            if short is not None:
                act = menu.addAction(self._type_icon(node_type), f"{spec.title}  ·  {short}",
                                     lambda t=node_type: self.addWiredRequested.emit(pin.name, "comp", t,
                                                                                     node_x, node_y))
                act.setToolTip(spec.description)


def landing_port(node_type, kind, want):
    """The first pin of `node_type` a wire of type `kind` can go to: an
    input ("in") or an output ("out"); None when it has none."""
    spec = dn.CATALOG[node_type]
    for port in (spec.inputs if want == "in" else spec.outputs):
        if port.type == kind and port.type in dn.WIRED_TYPES:
            return port.name
    return None


class NodesEditor(QWidget):
    """The Nodes view: the canvas and a status line under it."""

    fullscreenToggled = Signal(bool)    # its Full screen button (CadDesignView)

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self._doc = dn.DesignNodes()
        self._positions = {}
        self._controls = []             # the User Data controls (user_data.py)
        self._saved_entry = None        # the graph entry last loaded or saved
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.canvas = DesignNodeCanvas(self)
        layout.addWidget(self.canvas, stretch=1)
        self._status = QLabel()
        self._status.setWordWrap(True)
        self._say("")
        layout.addWidget(self._status)
        # The way back to the 3D tools (the Model toolbar, where the Nodes
        # workspace is picked, is hidden while the graph takes its place):
        # at the top, after View ▾, light so it is found at once.
        self.close_button = QPushButton("Quit Nodes")
        self.close_button.setFixedHeight(36)
        self.close_button.setStyleSheet(
            f"QPushButton {{ background-color: {QUIT_BUTTON_BG}; color: {QUIT_BUTTON_TEXT};"
            f" border: 1px solid {BORDER}; border-radius: 4px; padding: 0 14px; font-weight: 600; }}"
            f"QPushButton:hover {{ border-color: {ACCENT}; }}"
            f"QPushButton:pressed {{ border: 2px solid {ACCENT}; }}")
        self.close_button.setToolTip("Back to the Design workspace and its 3D toolbar")
        self.close_button.clicked.connect(self._close)
        self.canvas.add_bar_button(self.close_button)
        # Full screen: the graph alone in the whole window (the 3D view,
        # the top bar, the sidebar and the pages hidden); again: back.
        self.fullscreen_button = QPushButton()
        self.fullscreen_button.setCheckable(True)
        self.fullscreen_button.setFixedSize(40, 36)
        self.fullscreen_button.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 0px; }")
        self.fullscreen_button.setToolTip("Full screen: the graph in the whole window")
        self.fullscreen_button.setAccessibleName("Full screen")
        self.fullscreen_button.setIconSize(QSize(20, 20))
        self._show_fullscreen_icon(False)
        self.fullscreen_button.toggled.connect(self._show_fullscreen_icon)
        self.fullscreen_button.toggled.connect(self.fullscreenToggled)
        self.canvas.add_bar_button(self.fullscreen_button)
        c = self.canvas
        c.connectRequested.connect(self._connect)
        c.actionRequested.connect(self._action)
        c.valueEdited.connect(self._value_edited)
        c.addComponentRequested.connect(self._add_node)
        c.addWiredRequested.connect(self._add_wired)
        c.removeNodesRequested.connect(self._remove_nodes)
        c.layoutChanged.connect(self._remember_positions)
        c.selectionChanged.connect(self._on_selection)
        c.user_data_sources = self._user_data_sources
        self._data_menu = ControlMenu(self, lambda: (self._doc, self._controls), self._change_user_data,
                                      show=lambda pin: self._action("pin_mark", pin))
        self._selected = ""               # the node whose sketch the 3D view shows
        plugin.context.design.designChanged.connect(self._on_design_changed)
        # A build gave the Fillet / Chamfer nodes' edge numbers: the
        # selected one's show (the view's Numbers).
        events = getattr(plugin, "events", None)
        if events is not None and hasattr(events, "nodeEdgesChanged"):
            events.nodeEdgesChanged.connect(self.show_sketch)
        self.reload()

    def _close(self):
        self._plugin.show_nodes(False)

    def _show_fullscreen_icon(self, on):
        # As the machine 3D view's button: the exit icon while it is on.
        themed = app_icon("fullscreen_exit.svg" if on else "fullscreen.svg")
        if themed is not None:
            self.fullscreen_button.setIcon(themed)
        else:
            self.fullscreen_button.setText("⛶")
        self.fullscreen_button.setToolTip("Leave full screen" if on else "Full screen: the graph in the whole window")

    def is_fullscreen(self):
        return self.fullscreen_button.isChecked()

    def set_fullscreen(self, on):
        self.fullscreen_button.setChecked(bool(on))   # toggled: fullscreenToggled

    # -- the part -------------------------------------------------------------------

    def _model3d(self):
        design = self._plugin.context.design.current() or {}
        return list(design.get("model3d") or [])

    def reload(self):
        """The graph saved in the part (after an Undo, Redo or Open)."""
        model3d = self._model3d()
        entry = graph_entry(model3d)
        had_nodes = bool(self._doc.types)
        try:
            # A card moved here since the last save stays there when a change
            # made elsewhere (a User Data slider) didn't move it: moving a
            # card isn't an edit of the part, so the saved place is older.
            try:
                before = load_graph([self._saved_entry])[1] if self._saved_entry else {}
            except dn.NodeError:
                before = {}
            moved = self._positions
            self._doc, self._positions = load_graph(model3d)
            self._positions = {n: moved[n] if n in moved and before.get(n) == xy else xy
                               for n, xy in self._positions.items()}
            self._controls = load_user_data(model3d, self._doc)
        except dn.NodeError as exc:
            self._doc, self._positions, self._controls = dn.DesignNodes(), {}, []
            self._say(f"The saved node graph can't be read: {exc}", error=True)
        self._saved_entry = entry
        # Fitted only when it first shows nodes: a value changed elsewhere
        # (User Data, Undo) keeps the zoom and the place in the graph.
        self._show(fit=not had_nodes)
        if hand_made(model3d):
            self._say("This part was made with the 3D tools: nodes can't change it. Start a new design "
                      "(New, on the 2D page) to make a part with nodes.", error=True)
        elif not self._doc.types:
            self._say("Right-click (or hold) on the graph to add nodes: Plane XY → Sketch → Rectangle → "
                      "Extrude → Part. Drag from a pin to wire it; double tap a value to change it.")

    def _on_design_changed(self, _design):
        if not shiboken6.isValid(self):
            return
        if graph_entry(self._model3d()) != self._saved_entry:
            self.reload()

    def _show(self, fit=False):
        layout = self.canvas.layout()
        layout["positions"] = {n: list(xy) for n, xy in self._positions.items()}
        self.canvas.set_eyes({n: self._doc.eye(n) for n in self._doc.types if self._doc.eye(n) is not None})
        # User Data: a number is its own card ("Width = 120"), the inputs it
        # goes into say "width = Width" in its colour.
        self._controls = ud.load_controls(self._controls, self._doc)     # a removed node's go
        graph, cards = self._doc.graph(), {}
        for control in self._controls:
            number = ud.source_number(self._doc, control["pin"])
            if number is not None and number not in cards:
                value = value_text(ud.current_value(self._doc, control["pin"]))
                cards[number] = (f"{control['label']} = {value}", control["pin"], color_of(control),
                                 control.get("group") or "User Data")
                graph.nodes[number].label = control["label"]
        self.canvas.set_data_cards(cards)
        self.canvas.set_pin_marks({pin: (c["label"], color_of(c))
                                   for pin, c in ud.fed_by(self._doc, self._controls).items()})
        self.canvas.set_graph(graph, layout)
        if fit and self._positions:
            self.canvas.fit()
        self.show_sketch()

    # -- the selected node's sketch in the 3D view -----------------------------------

    def _on_selection(self, kind, name):
        self._selected = name.split(".", 1)[0] if kind and name else ""
        self.show_sketch()

    def show_sketch(self):
        """The selected node's sketch (a Sketch, a shape, an Extrude's) in
        the 3D view above the graph, so a sketch is seen while it is wired
        and sized, before (or without) an Extrude; nothing selected, or
        hidden: none."""
        view = getattr(self._plugin, "design_view", lambda: None)()
        if view is None or not hasattr(view, "set_node_sketch"):
            return
        selected = self._selected if self.isVisible() else None
        view.set_node_sketch(*node_sketch_drawing(self._doc, selected))
        if hasattr(view, "set_node_numbers"):
            view.set_node_numbers(*node_numbers(self._doc, selected, getattr(self._plugin, "node_edges", {})))

    def hideEvent(self, event):
        super().hideEvent(event)
        self.show_sketch()               # the eyes' sketches stay, not the selected one

    def showEvent(self, event):
        super().showEvent(event)
        self.show_sketch()

    def focus_node(self, name):
        """Show and select node `name` (the Browser's double tap on what it
        made); False when the graph has no such node."""
        if name not in self._doc.types:
            return False
        self.canvas.go_to("node", name)
        self._on_selection("node", name)
        return True

    def _say(self, text, error=False):
        self._status.setText(text)
        self._status.setStyleSheet(f"color: {STATUS_HIGH if error else TEXT_MUTED}; font-size: 12px; "
                                   f"padding: 4px 8px; background-color: {PANEL_BG};")

    def _edit(self, change, *args):
        """Apply `change` to the graph, then save the part; a refused change
        says why and leaves the part as it was."""
        if hand_made(self._model3d()):
            self._say("This part was made with the 3D tools: nodes can't change it.", error=True)
            return None
        try:
            result = change(*args)
        except dn.NodeError as exc:
            self._say(str(exc), error=True)
            self._show()
            return None
        self._save()
        return result

    def _save(self):
        self._remember_positions()
        previous, added = split_part(self._model3d())
        model3d, error = part_model3d(self._doc, self._positions, previous, added, self._controls)
        try:
            self._plugin.context.design.set_model3d(model3d)
        except ValueError as exc:
            self._say(f"Not saved: {exc}", error=True)
            return
        self._saved_entry = model3d[0]
        self._show()
        if error:
            self._say(f"{error}  (the part shows the nodes that work, without it and the nodes after it)",
                      error=True)
        else:
            # The Part's own body step is no feature to the user.
            count = sum(1 for f in model3d[1:1 + model3d[0]["count"]] if not f.get("part"))
            text = f"{len(self._doc.types)} nodes · {count} feature{'s' if count != 1 else ''} built from them"
            if added:
                text += f" · {len(added)} added with the 3D tools after them"
            self._say(text + ".")

    def _remember_positions(self):
        positions = self.canvas.layout().get("positions", {})
        self._positions = {n: [float(xy[0]), float(xy[1])] for n, xy in positions.items() if n in self._doc.types}

    # -- the canvas's requests ----------------------------------------------------------

    def _connect(self, a, b):
        self._edit(self._doc.connect, a, b)

    def _value_edited(self, pin, value):
        if self._control_of(pin.split(".", 1)[0]) is not None:
            # A User Data card's: checked by the inputs it goes into too.
            self._change_user_data(lambda doc, _controls: ud.set_value(doc, pin, value))
            return
        self._edit(self._doc.set_value, pin, value)

    def _add_node(self, node_type, x, y):
        if node_type.startswith("user_data:"):
            return self._new_user_data(node_type.split(":", 1)[1], x, y)
        name = self._edit(self._add_at, node_type, x, y)
        if name:
            self.canvas.select("node", name)
        return name

    def _add_at(self, node_type, x, y):
        name = self._doc.add_node(node_type)
        self.canvas.place(name, x, y)
        return name

    def _add_wired(self, pin, kind, node_type, x, y):
        """A wire dropped on empty graph, a node picked: the node there,
        wired to `pin`, one edit (one Undo)."""
        if kind == "user_data":
            self._add_user_data(node_type, pin, (x, y))
            return
        try:
            port, is_out = self._doc.port(pin)
        except dn.NodeError:
            return

        def add_and_wire():
            short = landing_port(node_type, port.type, "in" if is_out else "out")
            if short is None:
                raise dn.NodeError(f"A {dn.CATALOG[node_type].title} has no {port.type} pin.")
            name = self._add_at(node_type, x, y)
            self._doc.connect(pin, f"{name}.{short}")
            return name
        self._edit(add_and_wire)

    def _remove_nodes(self, names):
        def remove():
            for name in names:
                if name in self._doc.types:
                    self._doc.remove_node(name)
        self._edit(remove)

    def _new_user_data(self, kind, x, y):
        """A User Data card on its own at x, y (the Add menu), to wire into
        the inputs that take it."""
        name = ask_name(self, "Value")
        if name is None:
            return None

        def add():
            number = self._add_at("number", x, y)
            control = ud.new_control(self._doc, f"{number}.value", kind, name)
            self._controls = ud.add_control(self._controls, control)
            self._doc.set_label(number, name)
            return number
        number = self._edit_user_data(add)
        if number:
            self.canvas.select("node", number)
            self._say_added(name)
        return number

    def _add_user_data(self, kind, pin, at=None):
        """A User Data card for input `pin`, wired into it, as a `kind`
        control named by the user (at `at`, else left of its node). An
        option has no wires: its control is on the input itself."""
        source = self._doc.links.get(pin)
        number = source.split(".", 1)[0] if source else None
        if number is not None:
            if self._doc.types.get(number) != "number":
                self._say(f"{pin} takes a wire: its value comes from {self._doc.label(number)}.", error=True)
                return
            pin = f"{number}.value"
        try:
            control = ud.new_control(self._doc, pin, kind)
        except ud.UserDataError as exc:
            self._say(str(exc), error=True)
            return
        # A Number node with a name, or a value already in User Data: that name.
        old = next((c for c in self._controls if c["pin"] == pin), None)
        number = ud.source_number(self._doc, pin)
        default = old["label"] if old else self._doc.labels.get(number) or control["label"]
        name = ask_name(self, default)
        if name is None:
            return
        control["label"] = name
        control.update({k: old[k] for k in ("group", "color") if old and k in old})

        def add():
            self._remember_positions()
            controls = ud.add_control(self._controls, control)
            self._controls, made = ud.adopt(self._doc, controls, self._positions)
            for node in made:
                self.canvas.place(node, *(at or self._positions.get(node, (0.0, 0.0))))
            return True
        if self._edit_user_data(add):
            self._say_added(name)

    def _edit_user_data(self, change):
        """_edit, on a copy of the graph: a refusal half way (a limit, a
        value an input can't take) leaves it as it was."""
        def run():
            doc, controls = self._doc, self._controls
            self._doc = dn.DesignNodes.from_dict(doc.to_dict())
            try:
                return change()
            except (dn.NodeError, ud.UserDataError) as exc:
                self._doc, self._controls = doc, controls
                raise dn.NodeError(str(exc)) from None
        return self._edit(run)

    def _change_user_data(self, change):
        """A change from a card's ⋮ menu (ControlMenu)."""
        def run():
            new = change(self._doc, self._controls)
            if new is not None:
                self._controls = new
        self._edit_user_data(run)

    def _control_of(self, node):
        """The User Data control whose card node `node` is, or None."""
        pin = f"{node}.value"
        if self._doc.types.get(node) != "number":
            return None
        return next((c for c in self._controls if c["pin"] == pin), None)

    def _say_added(self, name):
        self._say(f"“{name}” is in the User Data tab (right column, beside Browser). Drag a wire from its card "
                  "into every input that takes it.")

    def _user_data_sources(self, pin):
        return [(c["pin"], c["label"]) for c in ud.shared_controls(self._doc, self._controls, pin)]

    def _share_user_data(self, control_pin, target):
        """Input `target` takes User Data value `control_pin` as well (a
        Number node in front of both when the value was a node's input),
        one edit (one Undo)."""
        self._remember_positions()

        def share():
            self._controls, number, made = ud.share_control(self._doc, self._controls, control_pin, target)
            if made:
                self.canvas.place(made, *ud.free_place(self._doc, self._positions, control_pin.split(".", 1)[0]))
            return number
        number = self._edit_user_data(share)
        if number:
            label = next((c["label"] for c in self._controls if c["pin"] == f"{number}.value"), number)
            self._say(f"{target} takes “{label}” too: change it in User Data, both follow.")

    def _action(self, action, name):
        if action.startswith("user_data:"):
            self._add_user_data(action.split(":", 1)[1], name)
            return
        if action.startswith("share:"):
            self._share_user_data(action.split(":", 1)[1], name)
            return
        if action == "remove_wire_from":
            # One of the wires into a pin that takes several ("output>input").
            out, _sep, inp = name.partition(">")
            self._edit(self._doc.disconnect_wire, out, inp)
        elif action in ("disconnect", "remove_wire", "remove_signal"):
            self._edit(self._doc.disconnect, name)
        elif action == "remove_node":
            self._edit(self._doc.remove_node, name)
        elif action == "set_value":
            self.canvas.edit_value(name)
        elif action == "clear_value":
            # Back to the catalog's default.
            try:
                port, _out = self._doc.port(name)
            except dn.NodeError:
                return
            if port.default is not None:
                self._edit(self._doc.set_value, name, port.default)
        elif action == "header_button":
            control = self._control_of(name)
            if control is not None:
                self._data_menu.popup(self.canvas.header_button_corner(name), control["pin"], control["kind"])
                return
            # The eye: an Extrude's body in the part (off: suppressed), a
            # sketch's drawing in the 3D view.
            if self._doc.eye(name) is not None:
                self._edit(self._doc.set_eye, name, not self._doc.eye(name))
        elif action == "rename_node":
            self._rename(name)
        elif action == "pin_mark":
            # A double tap on an input's User Data value, or its card's
            # Show in User Data: its control in the User Data tab.
            show = getattr(self._plugin, "show_user_data", None)
            control = ud.fed_by(self._doc, self._controls).get(name)
            if callable(show):
                show(control["pin"] if control is not None else name)
        elif action in ("choose_pins", "hide_pin", "unhide_pin", "unhide_pins", "rename_signal",
                        "container_ports"):
            self._say("Not in the Nodes view yet.")

    def _rename(self, node):
        """A double tap on a card's title: the node's name (its card, and its
        feature in the Browser); empty gives it back its id."""
        from cnc_ui.widgets.message_dialog import ask_text  # noqa: PLC0415

        if node not in self._doc.types:
            return
        control = self._control_of(node)
        if control is not None:
            self._data_menu.rename(control["pin"], control["kind"])
            return

        def check(text):
            text = text.strip()
            if len(text) > dn.MAX_LABEL or any(ord(c) < 32 or ord(c) == 127 for c in text):
                raise ValueError(f"Up to {dn.MAX_LABEL} plain characters.")
            return text
        name = ask_text(self, "Rename node", f"Name of {node} (empty: {node})", self._doc.label(node),
                        validator=check)
        if name is not None:
            self._edit(self._doc.set_label, node, name)


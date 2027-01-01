# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Browser: the design as a tree, at the top of the right column in 3D
(as CAD programs show it).

    <part name>
      Origin            [eye]    XY, XZ, YZ (tap: select the plane)
      Bodies            [eye]
        Body1           [eye]
      Sketches          [eye]
        Sketch1 ... SketchN [eye]   (double tap: edit it)
        SketchN (editing)        green, while one is drawn or edited
        SketchN (ready)          finished, waiting for Extrude (double tap: edit it)
      Features
        Extrude1, Fillet1, Chamfer1 ...  [eye]  (double tap: edit it)

The eyes (tap) hide or show the origin planes, the body, and the sketches
(drawn thin over the part; hidden at first) in the 3D view. A feature's
eye suppresses it: the part is built without it (saved with the design,
one Undo step), and its name turns grey.
Built again on every change (a design has a few dozen items at most).
"""

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBrush, QColor, QIcon
from PySide6.QtWidgets import QFrame, QHeaderView, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from cnc_ui.theme import (
    ACCENT_SELECTION,
    BORDER,
    PANEL_BG,
    STATUS_DOT_ACTIVE,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
)

from .sketch import describe
from .sketcher import sketch_outlines

_ROW = 34          # px: a row a finger can tap
_ICONS = Path(__file__).resolve().parent / "icons"
# Never shorter than a few rows, and as tall as the right column allows.
_MIN_HEIGHT = 5 * _ROW + 8
_FEATURE_ICONS = {"extrude": "extrude.svg", "fillet": "fillet.svg", "chamfer": "chamfer.svg",
                  "combine": "combine_bodies.svg"}
_FOLDER_ICONS = {"origin": "origin.svg", "body": "body.svg"}
_ROLE = Qt.UserRole
_NODE_ROLE = Qt.UserRole + 1     # the node that made the row (node-made part)
# Columns: the name, the eye, and the node mark. The node column shows
# between them (moved there in the header), so the eye keeps column 1.
_NODE_COLUMN = 2
_STYLE = (
    "QTreeWidget {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; border: none; outline: none; font-size: 13px;"
    "}"
    f"QTreeWidget::item {{ height: {_ROW}px; border: none; padding: 0 2px; }}"
    f"QTreeWidget::item:selected {{ background-color: {ACCENT_SELECTION}; color: {TEXT_STRONG}; }}"
)
_FRAME = (
    "QFrame#browser {"
    f"background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 6px;"
    "}"
)


def sketch_features(model3d):
    """The model3d indices of the features made from a sketch, in order:
    Sketch1 is the first of them."""
    return [i for i, f in enumerate(model3d) if f.get("type") == "extrude" and f.get("sketch")]


class Browser(QFrame):
    def __init__(self, plugin, on_edit=None, parent=None):
        super().__init__(parent)
        self.setObjectName("browser")
        self._on_edit = on_edit          # edit feature (index): the panel's
        self._shown_sketches = set()     # model3d indices drawn in the view
        self.setStyleSheet(_FRAME)
        self._plugin = plugin
        self._sketcher = plugin.sketcher
        self._origin_shown = True
        self._body_shown = True
        self._hidden_bodies = set()      # names of the bodies hidden in the view
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        # Its title is its tab's (Browser | User Data, in the right column).
        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderHidden(True)
        self.tree.setStyleSheet(_STYLE)
        self.tree.setMinimumHeight(_MIN_HEIGHT)
        self.tree.setIndentation(16)
        self.tree.setIconSize(QSize(22, 22))
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(_NODE_COLUMN, QHeaderView.ResizeToContents)
        header.moveSection(_NODE_COLUMN, 1)
        header.setStretchLastSection(False)
        self.tree.itemClicked.connect(self._on_clicked)
        self.tree.itemDoubleClicked.connect(self._on_double_clicked)
        layout.addWidget(self.tree, stretch=1)
        self._sketcher.changed.connect(self.refresh)
        plugin.context.design.designChanged.connect(self._on_design_changed)
        history = getattr(plugin, "history", None)
        if history is not None:
            history.changed.connect(self._on_history)
        # A build tells which bodies there are now.
        session = getattr(plugin, "session", None)
        if session is not None:
            session.built.connect(self._on_built)
        self.refresh()

    def _view(self):
        get = getattr(self._plugin, "design_view", None)
        return get() if callable(get) else None

    def _on_design_changed(self, _design):
        self.refresh()

    def _on_history(self, _rebuild):
        self.refresh()

    def _on_built(self, result):
        if getattr(result, "tag", None) != "draft":
            self.refresh()

    # -- the tree -------------------------------------------------------------------

    def refresh(self):
        design = self._plugin.context.design.current() or {}
        model3d = design.get("model3d", [])
        self.tree.blockSignals(True)
        self.tree.clear()
        root = QTreeWidgetItem([design.get("name") or "Untitled", "", ""])
        self.tree.addTopLevelItem(root)
        origin = self._item(root, "Origin", ("origin",), shown=self._origin_shown)
        origin.setIcon(0, QIcon(str(_ICONS / "origin.svg")))
        for name in ("XY", "XZ", "YZ"):
            self._item(origin, name, ("plane", name)).setIcon(0, QIcon(str(_ICONS / "plane.svg")))
        # The bodies the last build made (New Body adds one, a join merges
        # them); before the first build, one when there is a part. Each has
        # its own eye; the Bodies eye shows or hides them all.
        names = list(getattr(self._plugin, "bodies", []) or [])
        if not names and model3d:
            names = ["Body1"]
        history = getattr(self._plugin, "history", None)
        if history is None or not history.rolled_back():
            # Rolled back (History), a body not made yet keeps its eye.
            self._hidden_bodies &= set(names)
        bodies = self._item(root, "Bodies", ("bodies",),
                            shown=not names or not self._hidden_bodies >= set(names))
        made = self._graph_bodies(model3d)
        titles = self._graph_body_titles(model3d)
        for index, name in enumerate(names):
            item = self._item(bodies, titles.get(name, name), ("body", index, name),
                              shown=name not in self._hidden_bodies)
            item.setIcon(0, QIcon(str(_ICONS / "body.svg")))
            if name in made:
                self._mark_node(item, made[name])
        self._apply_hidden_bodies(names)
        indices = sketch_features(model3d)
        self._shown_sketches &= set(indices)
        sketches = self._item(root, "Sketches", ("sketches",),
                              shown=bool(indices) and self._shown_sketches == set(indices))
        editing = self._sketcher.editing if self._sketcher.state == "sketching" else None
        for n, index in enumerate(indices, start=1):
            item = self._item(sketches, f"Sketch{n}" + (" (editing)" if index == editing else ""),
                              ("sketch", index), shown=index in self._shown_sketches)
            item.setIcon(0, QIcon(str(_ICONS / "new_sketch.svg")))
            node = self._node_of(index, sketch=True)
            self._mark_node(item, node)
            if node is not None and index != editing:
                # A Sketch node's name (renamed on its card) for its row.
                from .node_view import node_label  # noqa: PLC0415

                item.setText(0, node_label(model3d, node) or item.text(0))
            if index == editing:
                self._mark_editing(item)
        if self._sketcher.state == "sketching" and editing is None:
            self._mark_editing(self._item(sketches, f"Sketch{len(indices) + 1} (editing)", ("new",)))
        elif self._sketcher.finished is not None:
            ready = self._item(sketches, f"Sketch{len(indices) + 1} (ready)", ("finished",))
            ready.setIcon(0, QIcon(str(_ICONS / "new_sketch.svg")))
            ready.setToolTip(0, "Finished: tap Extrude, or double tap to change it")
        # Construction planes (Offset Plane): their own folder; the eye
        # shows or hides one in the view (saved with the design).
        planes = [(i, f) for i, f in enumerate(model3d) if f.get("type") == "plane"]
        if planes:
            construction = self._item(root, "Construction", ("construction",))
            construction.setIcon(0, QIcon(str(_ICONS / "offset_plane.svg")))
            for n, (index, feature) in enumerate(planes, start=1):
                name = feature.get("name") if isinstance(feature.get("name"), str) and feature.get("name") \
                    else f"Plane{n}"
                item = self._item(construction, name, ("feature", index), shown=not feature.get("hidden"))
                item.setIcon(0, QIcon(str(_ICONS / "plane.svg")))
                item.setToolTip(0, "Double tap to change it; sketch on it with New Sketch")
                item.setToolTip(1, "Show or hide it in the 3D view")
        self._show_planes(model3d)
        features = self._item(root, "Features", ("features",))
        counts = {}
        for index, feature in enumerate(model3d):
            kind = str(feature.get("type", "feature"))
            if kind in ("plane", "nodes") or (kind == "combine" and feature.get("part")):
                # Under Construction; the node graph (Nodes view); a Part
                # node's body (under Bodies, by its name).
                continue
            counts[kind] = counts.get(kind, 0) + 1
            suppressed = bool(feature.get("hidden"))
            label = feature.get("name") if isinstance(feature.get("name"), str) and feature.get("name") \
                else f"{kind.title()}{counts[kind]}"
            item = self._item(features, label, ("feature", index), shown=not suppressed)
            item.setToolTip(0, describe(feature) + (" · suppressed" if suppressed else ""))
            item.setToolTip(1, "Bring it back into the part" if suppressed
                            else "Suppress: build the part without it")
            later = history is not None and index >= history.count()
            if later:
                item.setToolTip(0, item.toolTip(0) + " · after the History marker, not shown")
            if suppressed or later:
                item.setForeground(0, QBrush(QColor(TEXT_MUTED)))
            if kind in _FEATURE_ICONS:
                item.setIcon(0, QIcon(str(_ICONS / _FEATURE_ICONS[kind])))
            self._mark_node(item, self._node_of(index))
        self.tree.expandAll()
        origin.setExpanded(False)
        self.tree.blockSignals(False)
        self._show_sketches(model3d)

    @staticmethod
    def _item(parent, text, data, shown=None):
        item = QTreeWidgetItem([text, "", ""])
        item.setData(0, _ROLE, data)
        if shown is not None:
            # The eye: tap it to show or hide this in the 3D view.
            item.setIcon(1, QIcon(str(_ICONS / ("eye.svg" if shown else "eye_off.svg"))))
            item.setData(1, _ROLE, bool(shown))
            item.setToolTip(1, "Hide in the 3D view" if shown else "Show in the 3D view")
        parent.addChild(item)
        return item

    # -- what the node graph made -------------------------------------------------------

    def _node_of(self, index, sketch=False):
        """The node that made feature `index` (for its sketch: the Sketch
        node it starts from), or None."""
        get = getattr(self._plugin, "sketch_node" if sketch else "graph_node", None)
        return get(index) if callable(get) else None

    def _graph_bodies(self, model3d):
        """{body name: the node that made it} for a node-made part."""
        made = {}
        for index, feature in enumerate(model3d):
            body = feature.get("body") if isinstance(feature, dict) else None
            if isinstance(body, str) and body and body not in made:
                node = self._node_of(index)
                if node is not None:
                    made[body] = node
        return made

    def _graph_body_titles(self, model3d):
        """{body name: the name of the node that made it} (a node renamed
        on its card shows that name here too)."""
        titles = {}
        for index, feature in enumerate(model3d):
            body = feature.get("body") if isinstance(feature, dict) else None
            name = feature.get("name") if isinstance(feature, dict) else None
            if isinstance(body, str) and body and isinstance(name, str) and name \
                    and self._node_of(index) is not None:
                titles.setdefault(body, name)
        return titles

    @staticmethod
    def _mark_node(item, node):
        """A row the node graph made: its own icon kept, the node icon left
        of its eye (tap it, or double tap the row, to show the node)."""
        if node is None:
            return
        item.setData(0, _NODE_ROLE, node)
        item.setIcon(_NODE_COLUMN, QIcon(str(_ICONS / "node.svg")))
        item.setToolTip(_NODE_COLUMN, f"Made with nodes ({node}): tap to show the node")

    @staticmethod
    def _mark_editing(item):
        item.setForeground(0, QBrush(QColor(STATUS_DOT_ACTIVE)))
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)

    # -- actions ----------------------------------------------------------------------

    def _on_clicked(self, item, column):
        data = item.data(0, _ROLE)
        node = item.data(0, _NODE_ROLE)
        if column == _NODE_COLUMN and node and hasattr(self._plugin, "focus_node"):
            self._plugin.focus_node(node)
            return
        if column == 1 and item.data(1, _ROLE) is not None:
            self._toggle_eye(data, not item.data(1, _ROLE))
            return
        view = self._view()
        if data and data[0] == "plane" and view is not None and self._sketcher.state == "idle":
            view.set_selection(("plane", data[1]))

    def _on_double_clicked(self, item, column):
        data = item.data(0, _ROLE)
        if column == 1 and item.data(1, _ROLE) is not None:
            return  # a double tap on an eye: two toggles already
        node = item.data(0, _NODE_ROLE)
        if node and hasattr(self._plugin, "focus_node"):
            # Made with nodes: changed there; its node shown and selected.
            self._plugin.focus_node(node)
            return
        if data and data[0] == "sketch" and self._sketcher.state == "idle":
            if self._from_graph(data[1]):
                return
            self._sketcher.edit_sketch(data[1])
        elif data and data[0] == "finished":
            self._sketcher.reopen_finished()
        elif data and data[0] == "feature" and self._on_edit is not None:
            self._on_edit(data[1])

    def _show_planes(self, model3d):
        """The construction planes the view draws (the shown ones), named
        "C<index>": what New Sketch and To Object pick."""
        view = self._view()
        if view is None or not hasattr(view, "set_construction_planes"):
            return
        from .plane_tool import named_plane, plane_size  # noqa: PLC0415

        size = plane_size(self._plugin.part_size()) if hasattr(self._plugin, "part_size") else 60.0
        shown = []
        for index, feature in enumerate(model3d[:self._built_count(model3d)]):
            if feature.get("type") == "plane" and not feature.get("hidden"):
                found = named_plane(model3d, f"C{index}")
                if found is not None:
                    shown.append((f"C{index}", found[0], found[1], size))
        view.set_construction_planes(shown)

    def _apply_hidden_bodies(self, names):
        """The view leaves the hidden bodies out (by index in this build)."""
        view = self._view()
        if view is not None and hasattr(view, "set_hidden_bodies"):
            view.set_hidden_bodies([i for i, name in enumerate(names) if name in self._hidden_bodies])

    def _built_count(self, model3d):
        """The features before the History marker (all without one)."""
        history = getattr(self._plugin, "history", None)
        return len(model3d) if history is None else history.count()

    def _show_sketches(self, model3d):
        view = self._view()
        if view is None or not hasattr(view, "set_shown_sketches"):
            return
        lines = []
        count = self._built_count(model3d)
        shown = {i for i in self._shown_sketches if i < count}
        history = getattr(self._plugin, "history", None)
        if history is not None and history.shown_sketch() is not None:
            shown.add(history.shown_sketch())       # the step the marker is at
        for index in sorted(shown):
            if 0 <= index < len(model3d):
                lines += sketch_outlines(model3d[index])
        view.set_shown_sketches(lines)

    def _toggle_eye(self, data, shown):
        view = self._view()
        if data[0] == "origin":
            self._origin_shown = shown
            if view is not None:
                view.set_origin_visible(shown)
        elif data[0] == "bodies":
            names = list(getattr(self._plugin, "bodies", []) or [])
            self._hidden_bodies = set() if shown else set(names)
            self._apply_hidden_bodies(names)
        elif data[0] == "body":
            name = data[2] if len(data) > 2 else None
            if name is not None:
                (self._hidden_bodies.discard if shown else self._hidden_bodies.add)(name)
                self._apply_hidden_bodies(list(getattr(self._plugin, "bodies", []) or []))
        elif data[0] == "sketches":
            model3d = (self._plugin.context.design.current() or {}).get("model3d", [])
            self._shown_sketches = set(sketch_features(model3d)) if shown else set()
        elif data[0] == "sketch":
            if shown:
                self._shown_sketches.add(data[1])
            else:
                self._shown_sketches.discard(data[1])
        elif data[0] == "feature":
            node = self._node_of(data[1])
            if node is not None and hasattr(self._plugin, "set_node_eye"):
                # Made with nodes: the node's eye (the graph writes the
                # feature again on its next edit, so it is set there).
                try:
                    self._plugin.set_node_eye(node, shown)
                except ValueError as exc:
                    self._sketcher.message.emit(str(exc))
                    self.refresh()
                return
            if self._from_graph(data[1]):
                self.refresh()              # the eye back as it was
                return
            # The design changes: designChanged refreshes the tree.
            self._sketcher.set_suppressed(data[1], not shown)
            return
        self.refresh()

    def _from_graph(self, index):
        """True (and says so) for a feature of the node graph: the graph
        writes it again on its next edit, so it changes only with nodes."""
        if not bool(getattr(self._plugin, "graph_feature", lambda _i: False)(index)):
            return False
        self._sketcher.message.emit("This feature is made with nodes: change it in the Nodes view (top right).")
        return True


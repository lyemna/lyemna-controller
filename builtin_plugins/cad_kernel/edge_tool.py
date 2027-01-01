# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Fillet and Chamfer: pick edges of the part in the 3D view, give a size,
and add the feature to the design's model3d; or change an existing one's
size (a double tap in the Browser).

Owned by the plugin (like the Sketcher), so a theme change, which makes
the view again, keeps the picked edges. The view reports taps on edges
(CadView.edgePicked, indices into the last model's lines); the plugin
keeps each line's exact middle point (CadResult.edge_mids), which is what
the feature stores: the worker finds the edge through that point again at
each build (worker.find_edges).

No mode to choose ("auto", since plugin 0.42.0): what is under the
pointer decides, and lights up before the tap - an edge takes its tangent
chain (the edges that run on smoothly from it; a sharp edge is its own),
a face all its edges. A tap adds them, or drops them when all are picked
already. No selection box: a drag always turns the view. The kernel sends each edge's faces and chain with the
mesh (plugin.edge_faces / edge_chains / edge_bodies). The other modes
(Edge, Chain, Face, Body) and Remove stay for scripts and tests. The
panel lists the picked edges, each with its own remove button.

Its values are in the 3D view's floating panel (sketch_panel.ViewPanel).
While they are set, the part is previewed with them (plugin.set_draft):
the view draws the preview but keeps the saved part's edges for picking.
"""

from PySide6.QtCore import QObject, Signal

from . import sketch as sk
from .history import with_new

KINDS = {"fillet": ("Fillet", "Radius", "round"), "chamfer": ("Chamfer", "Distance", "bevel")}
MAX_EDGES = 100          # worker.MAX_EDGE_REFS
DEFAULT_SIZE = 2.0
MIN_SIZE, MAX_SIZE = 0.01, 1000.0
# Selection modes: (value, name) in the panel's order.
MODES = (("auto", "Auto"), ("edge", "Edge"), ("chain", "Chain"), ("face", "Face"), ("body", "Body"))
# What the view lets a tap take in each mode (CadView.set_edge_targets).
_TARGETS = {"auto": "both", "edge": "edge", "chain": "edge", "face": "face", "body": "both"}
_MODE_HINTS = {"auto": "tap an edge or a face", "edge": "tap the edges",
               "chain": "tap an edge: its tangent chain comes too",
               "face": "tap a face: all its edges", "body": "tap the part: all its edges"}


class EdgeTool(QObject):
    changed = Signal()          # tool, size or picked edges changed: refresh the panel
    message = Signal(str)       # a hint or a problem, for the panel

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin
        self._view = None
        self.kind = None            # "fillet", "chamfer" or None (not picking)
        self.selected = []          # picked edges, indices into the last model's lines
        self.mode = "auto"          # what a tap takes (MODES), kept between uses
        self.removing = False       # Remove: a tap drops instead of adding
        self.size = {"fillet": DEFAULT_SIZE, "chamfer": DEFAULT_SIZE / 2}
        # An existing fillet / chamfer whose size is being changed (its
        # model3d index), or None.
        self.editing = None
        self.edit_size = DEFAULT_SIZE
        plugin.context.design.designChanged.connect(self._on_design_changed)

    def _on_design_changed(self, _design):
        # An Undo or a delete: the edited feature may be gone or moved.
        if self.editing is not None and self.feature() is None:
            self.cancel()

    # -- the view -------------------------------------------------------------

    def attach_view(self, view):
        self._view = view
        view.edgePicked.connect(self._on_edge)
        if hasattr(view, "edgeFacePicked"):
            view.edgeFacePicked.connect(self._on_face)
        if self.kind is not None:
            view.set_input_mode("edge")
            self._set_view_targets()
            view.set_selected_edges(self.selected)

    def detach_view(self, view):
        if self._view is view:
            self._view = None

    # -- states ---------------------------------------------------------------

    def active(self):
        """Picking edges, or changing a feature's size: the form shows."""
        return self.kind is not None or self.editing is not None

    def form_kind(self):
        """"fillet" / "chamfer" for the form (picking or editing), or None."""
        if self.kind is not None:
            return self.kind
        feature = self.feature()
        return feature.get("type") if feature is not None else None

    def feature(self):
        """The feature being edited, or None."""
        if self.editing is None:
            return None
        model3d = self._model3d()
        if not 0 <= self.editing < len(model3d) or model3d[self.editing].get("type") not in KINDS:
            return None
        return model3d[self.editing]

    def current_size(self):
        return self.edit_size if self.editing is not None else self.size.get(self.kind, DEFAULT_SIZE)

    def start(self, kind):
        """Start picking edges for a fillet or a chamfer."""
        if kind not in KINDS:
            raise ValueError(f"unknown edge tool {kind!r}")
        mids = self._plugin.edge_mids
        if mids is None or not len(mids):
            self.message.emit(f"{KINDS[kind][0]} needs a part with edges: make one first "
                              "(New Sketch, then Extrude).")
            return False
        self.editing = None
        self.kind = kind
        self.selected = []
        self.removing = False
        if not self.mode_available(self.mode):
            self.mode = "auto"
        if self._view is not None:
            self._view.set_input_mode("edge")
            self._set_view_targets()
            self._view.set_selected_edges([])
        name, _size, _verb = KINDS[kind]
        self.message.emit(f"{name}: {_MODE_HINTS[self.mode]}.")
        self._update_draft()
        self.changed.emit()
        return True

    def edit(self, index):
        """Change the size of fillet / chamfer `index` (its edges kept)."""
        model3d = self._model3d()
        if not 0 <= index < len(model3d) or model3d[index].get("type") not in KINDS:
            return False
        if model3d[index].get("rule") is not None:
            return False        # a node's (edges by rule): changed in the Nodes view
        self._stop_picking()
        self.editing = index
        self.edit_size = float(model3d[index].get("size", DEFAULT_SIZE))
        self.message.emit(f"Editing feature {index + 1}: change the size, then OK (or Delete).")
        self._update_draft()
        self.changed.emit()
        return True

    def cancel(self):
        if not self.active():
            return
        self._stop_picking()
        self.editing = None
        self._update_draft()
        self.changed.emit()

    def _stop_picking(self):
        self.kind = None
        self.selected = []
        if self._view is not None:
            self._view.set_selected_edges([])
            self._view.set_input_mode(None)

    def clear(self):
        self.selected = []
        if self._view is not None:
            self._view.set_selected_edges([])
        self._update_draft()
        self.changed.emit()

    def set_size(self, size):
        """The size typed in the form: the preview follows."""
        size = float(size)
        if self.editing is not None:
            self.edit_size = size
        elif self.kind is not None:
            self.size[self.kind] = size
        self._update_draft()

    # -- selection modes ------------------------------------------------------------

    def _edge_count(self):
        mids = self._plugin.edge_mids
        return len(mids) if mids is not None else 0

    def _links(self, name):
        """plugin.edge_<name> when it matches the model's edges, else None."""
        values = getattr(self._plugin, f"edge_{name}", None)
        return values if values is not None and len(values) == self._edge_count() else None

    def mode_available(self, mode):
        """Chain and Face need the edges' links from the kernel (a kernel
        from before 0.38.0 sends none)."""
        if mode == "chain":
            return self._links("chains") is not None
        if mode == "face":
            return self._links("faces") is not None
        return mode in ("auto", "edge", "body")

    def set_mode(self, mode):
        if mode not in dict(MODES):
            raise ValueError(f"unknown selection mode {mode!r}")
        if not self.mode_available(mode):
            self.message.emit("This mode needs the part rebuilt by the new kernel: change the part once.")
            return
        self.mode = mode
        self._set_view_targets()
        if self.kind is not None:
            self.message.emit(f"{KINDS[self.kind][0]}: {_MODE_HINTS[mode]}.")
        self.changed.emit()

    def set_removing(self, removing):
        self.removing = bool(removing)
        self.changed.emit()

    def _set_view_targets(self):
        if self._view is not None and hasattr(self._view, "set_edge_targets"):
            self._view.set_edge_targets(_TARGETS[self.mode], self.group)

    def group(self, kind, index):
        """The edges a tap on edge / face `index` takes in this mode."""
        count = self._edge_count()
        if kind == "edge":
            if not 0 <= index < count:
                return []
            if self.mode in ("chain", "auto"):
                # (No chains from an old kernel: the edge alone.)
                chains = self._links("chains")
                if chains is not None:
                    return [i for i in range(count) if chains[i] == chains[index]]
            if self.mode == "body":
                bodies = self._links("bodies")
                if bodies is not None:
                    return [i for i in range(count) if bodies[i] == bodies[index]]
            return [index]
        if kind == "face":
            faces = self._links("faces")
            if self.mode in ("face", "auto"):
                return [i for i in range(count) if faces is not None and index in faces[i]]
            if self.mode == "body":
                bodies = self._links("bodies")
                face_bodies = [face.get("body", 0) if isinstance(face, dict) else 0
                               for face in getattr(self._plugin, "faces", [])]
                if bodies is not None and 0 <= index < len(face_bodies):
                    return [i for i in range(count) if bodies[i] == face_bodies[index]]
        return []

    def _on_edge(self, index):
        self._take(self.group("edge", index))

    def _on_face(self, index):
        self._take(self.group("face", index))

    def _take(self, edges):
        """A tap: add these edges, or drop them (Remove, or all picked)."""
        if self.kind is None or not edges:
            return
        if self.removing or all(i in self.selected for i in edges):
            self.selected = [i for i in self.selected if i not in edges]
        else:
            new = [i for i in edges if i not in self.selected]
            room = MAX_EDGES - len(self.selected)
            if len(new) > room:
                self.message.emit(f"At most {MAX_EDGES} edges at a time: OK these, then add more.")
                new = new[:max(0, room)]
                if not new:
                    return
            self.selected += new
        self._selection_changed()

    def remove_edge(self, index):
        """The list's remove button: drop one picked edge."""
        if index in self.selected:
            self.selected.remove(index)
            self._selection_changed()

    def _selection_changed(self):
        if self._view is not None:
            self._view.set_selected_edges(self.selected)
        self._update_draft()
        self.changed.emit()

    def model_rebuilt(self):
        """A new model came back: its edges are numbered anew, so the picked
        ones no longer mean anything."""
        if self.kind is not None and self.selected:
            self.selected = []
            self._update_draft()
            self.message.emit("The part changed: pick the edges again.")
            self.changed.emit()

    # -- the feature --------------------------------------------------------------

    def _model3d(self):
        return list((self._plugin.context.design.current() or {}).get("model3d", []))

    def _new_feature(self, size):
        mids = self._plugin.edge_mids
        if mids is None or not self.selected or max(self.selected) >= len(mids):
            return None
        return {"type": self.kind, "size": float(size),
                "edges": [[float(v) for v in mids[i]] for i in self.selected]}

    def _update_draft(self):
        """The preview: the features with this one as set now, or none."""
        set_draft = getattr(self._plugin, "set_draft", None)
        if set_draft is None:
            return
        size = self.current_size()
        draft = None
        if MIN_SIZE <= size <= MAX_SIZE:
            if self.editing is not None and self.feature() is not None:
                draft = self._model3d()
                draft[self.editing] = dict(draft[self.editing], size=size)
            elif self.kind is not None:
                feature = self._new_feature(size)
                if feature is not None:
                    draft = with_new(self._plugin, self._model3d(), feature)
        set_draft(draft)

    def apply(self, size=None):
        """OK: add the feature (or the edited one's new size; one Undo step
        each); ValueError when it can't be."""
        if self.editing is not None:
            return self.update_size(self.editing, self.edit_size if size is None else size)
        if self.kind is None:
            raise ValueError("Tap Fillet or Chamfer first.")
        if not self.selected:
            raise ValueError("Tap at least one edge of the part.")
        size = self.size[self.kind] if size is None else size
        if not size > 0:
            raise ValueError("The size must be more than 0 mm.")
        feature = self._new_feature(size)
        if feature is None:
            raise ValueError("The part changed: pick the edges again.")
        self._plugin.context.design.set_model3d(with_new(self._plugin, self._model3d(), feature))
        self.size[self.kind] = float(size)
        self.cancel()
        self.message.emit(f"Added: {sk.describe(feature)}.")
        return feature

    def update_size(self, index, size):
        """A new radius / distance for fillet or chamfer `index` (its edges
        kept); ValueError when it can't be."""
        if not MIN_SIZE <= size <= MAX_SIZE:
            raise ValueError("The size must be 0.01 to 1000 mm.")
        model3d = self._model3d()
        if not 0 <= index < len(model3d) or model3d[index].get("type") not in KINDS:
            raise ValueError("That feature is gone (Undo?).")
        feature = dict(model3d[index], size=float(size))
        model3d[index] = feature
        self._plugin.context.design.set_model3d(model3d)
        if self.editing == index:
            self.editing = None
            self._update_draft()
            self.changed.emit()
        self.message.emit(f"Updated: {index + 1}. {sk.describe(feature)}.")
        return feature

    def delete(self):
        """Delete: the edited fillet / chamfer goes (Undo brings it back)."""
        index = self.editing
        self.editing = None
        self._update_draft()
        self.changed.emit()
        if index is not None:
            self._plugin.sketcher.delete_feature(index)

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Offset Plane: a construction plane, a distance from an origin plane
(picked at the axes: XY, XZ, YZ), a flat face of the part, or another
construction plane. Saved in the design's model3d as

    {"type": "plane", "name": "Plane1", "origin": [x, y, z], "normal": [...],
     "ref": {"label": "XY", "origin": [...], "normal": [...]}, "distance": mm}

(`origin` = ref origin + distance x normal; `hidden` hides it in the view:
the Browser's Construction eye). The worker checks it and leaves it out
of the solid. A plane is sketched on (New Sketch, a double tap) and is an
object for Extrude's To Object, as the origin planes are.

Owned by the plugin, like the Extrude tool: the 3D view's floating panel
shows its values (sketch_panel.ViewPanel). While it is open the plane is
previewed in orange with an arrow on it: a drag on the arrow sets the
distance (view.arrowMoved).
"""

import math

from PySide6.QtCore import QObject, Signal

from . import sketch as sk
from .history import with_new
from .sketcher import ORIGIN_PLANES

MAX_DISTANCE = 5000.0
PLANE_KEY = "plane"          # the drag arrow's key


def plane_size(part_size):
    """How big a construction plane is drawn (mm): a bit over half the
    part, at least 30 mm."""
    return max(30.0, 0.6 * float(part_size))


def named_plane(model3d, name):
    """(origin, normal, label) of plane `name`: an origin plane ("XY",
    "XZ", "YZ") or a construction plane ("C<index>" into model3d); None."""
    if name in ORIGIN_PLANES:
        return [0.0, 0.0, 0.0], list(ORIGIN_PLANES[name]), name
    if isinstance(name, str) and name.startswith("C") and name[1:].isdigit():
        index = int(name[1:])
        if 0 <= index < len(model3d) and model3d[index].get("type") == "plane":
            f = model3d[index]
            try:
                origin = [float(c) for c in f["origin"]]
                normal = [float(c) for c in sk._unit(f["normal"])]
            except (KeyError, TypeError, ValueError):
                return None
            if len(origin) != 3 or not all(math.isfinite(c) for c in origin):
                return None
            return origin, normal, f.get("name") or f"Plane{index + 1}"
    return None


class PlaneTool(QObject):
    changed = Signal()
    message = Signal(str)

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin
        self.active = False
        self.editing = None          # the model3d index being edited, or None
        self.ref = None              # {"label", "origin", "normal"}: what it is offset from
        self.distance = 0.0
        plugin.context.design.designChanged.connect(self._on_design_changed)
        plugin.sketcher.changed.connect(self._on_sketcher_changed)

    def _model3d(self):
        return list((self._plugin.context.design.current() or {}).get("model3d", []))

    def _view(self):
        get = getattr(self._plugin, "design_view", None)
        return get() if callable(get) else None

    def _on_sketcher_changed(self):
        if self._plugin.sketcher.state != "idle":
            self.cancel()

    def _on_design_changed(self, _design):
        if self.active and self.editing is not None:
            model3d = self._model3d()
            if not 0 <= self.editing < len(model3d) or model3d[self.editing].get("type") != "plane":
                self.cancel()

    def default_name(self):
        return f"Plane{sum(1 for f in self._model3d() if f.get('type') == 'plane') + 1}"

    def feature(self):
        model3d = self._model3d()
        if self.editing is None or not 0 <= self.editing < len(model3d):
            return None
        return model3d[self.editing]

    # -- opening and closing -----------------------------------------------------

    def open_new(self):
        """Offset Plane on the toolbar. A plane or a flat face selected
        already is its reference."""
        self.editing = None
        self.ref = None
        self.distance = 0.0
        self.active = True
        view = self._view()
        if view is not None:
            picked = view.selection() if hasattr(view, "selection") else None
            if picked is not None:
                self.pick(picked)
                view.clear_selection()
        self.message.emit("Offset Plane: tap a plane at the axes (XY, XZ, YZ), a flat face or a "
                          "construction plane, then set the distance (or drag the arrow).")
        self._update_view()
        self.changed.emit()

    def edit(self, index):
        """Plane `index` (a double tap in the Browser): its distance and
        reference again."""
        model3d = self._model3d()
        if not 0 <= index < len(model3d) or model3d[index].get("type") != "plane":
            return False
        f = model3d[index]
        ref = f.get("ref") if isinstance(f.get("ref"), dict) else None
        try:
            if ref is None:
                ref = {"label": "Plane", "origin": list(f["origin"]), "normal": list(f["normal"])}
                distance = 0.0
            else:
                distance = float(f.get("distance") or 0.0)
            self.ref = {"label": str(ref.get("label") or "Plane"), "origin": [float(c) for c in ref["origin"]],
                        "normal": [float(c) for c in sk._unit(ref["normal"])]}
        except (KeyError, TypeError, ValueError):
            self.message.emit("This plane can't be opened: delete it and make it again.")
            return False
        self.editing = index
        self.distance = distance
        self.active = True
        self.message.emit(f"Editing {f.get('name') or 'the plane'}: change the distance or the plane, then OK.")
        self._update_view()
        self.changed.emit()
        return True

    def cancel(self):
        if not self.active:
            return
        self.active = False
        self.editing = None
        self._update_view()
        self.changed.emit()

    # -- values ------------------------------------------------------------------

    def pick(self, picked):
        """A tap in the 3D view: an origin plane, a construction plane or a
        flat face becomes the reference. True when the tap was taken."""
        if not self.active or picked is None:
            return False
        kind, what = picked
        if kind == "plane":
            found = named_plane(self._model3d(), what)
            if found is None:
                return False
            if self.editing is not None and what == f"C{self.editing}":
                self.message.emit("A plane can't be offset from itself: pick another one.")
                return True
            origin, normal, label = found
        elif kind == "face":
            faces = getattr(self._plugin, "faces", [])
            face = faces[what] if 0 <= what < len(faces) else {}
            if not face.get("planar"):
                self.message.emit("Offset Plane needs a flat face: tap another one.")
                return True
            origin, normal, label = list(face["origin"]), list(face["normal"]), f"Face {what + 1}"
        else:
            return False
        self.ref = {"label": label, "origin": [float(c) for c in origin],
                    "normal": [float(c) for c in sk._unit(normal)]}
        self.message.emit(f"Offset from {label}: set the distance (or drag the arrow), then OK.")
        self._update_view()
        self.changed.emit()
        return True

    def clear_ref(self):
        """The reference's ×: pick another one."""
        self.ref = None
        self._update_view()
        self.changed.emit()

    def set_distance(self, value, from_arrow=False):
        value = float(value)
        if not abs(value) <= MAX_DISTANCE:
            raise ValueError(f"The distance must be -{MAX_DISTANCE:g} to {MAX_DISTANCE:g} mm.")
        self.distance = value
        self._update_view(arrow=not from_arrow)
        if from_arrow:
            self.changed.emit()      # the panel's field shows the dragged value

    def result(self):
        """(origin, normal) of the plane as set now, or None."""
        if self.ref is None:
            return None
        n = self.ref["normal"]
        return [self.ref["origin"][k] + self.distance * n[k] for k in range(3)], list(n)

    def _update_view(self, arrow=True):
        view = self._view()
        if view is None:
            return
        if hasattr(view, "set_planes_wanted"):
            view.set_planes_wanted(self.active and self.ref is None)
        shown = self.result() if self.active else None
        size = plane_size(self._plugin.part_size()) if hasattr(self._plugin, "part_size") else 60.0
        if hasattr(view, "set_plane_preview"):
            view.set_plane_preview(shown[0] if shown else None, shown[1] if shown else None, size)
        if arrow and hasattr(view, "set_drag_arrow"):
            if shown is None:
                view.set_drag_arrow(None)
            else:
                view.set_drag_arrow(PLANE_KEY, self.ref["origin"], self.ref["normal"], self.distance, size * 0.35)

    # -- actions -------------------------------------------------------------------

    def apply(self):
        """OK: add the plane, or change the one being edited (one Undo
        step); ValueError when there is no reference yet."""
        shown = self.result()
        if shown is None:
            raise ValueError("Pick a plane at the axes, a flat face or a construction plane first.")
        model3d = self._model3d()
        old = self.feature() if self.editing is not None else None
        name = (old or {}).get("name") or self.default_name()
        feature = {"type": "plane", "name": sk.clean_name(name, "plane name"), "origin": shown[0],
                   "normal": shown[1], "ref": dict(self.ref), "distance": self.distance}
        if old is not None and old.get("hidden"):
            feature["hidden"] = True
        if self.editing is not None:
            model3d[self.editing] = feature
        else:
            model3d = with_new(self._plugin, model3d, feature)
        self._plugin.context.design.set_model3d(model3d)
        self.message.emit(f"{'Updated' if old else 'Added'}: {name}, {self.distance:g} mm from {self.ref['label']}.")
        self.active = False
        self.editing = None
        self._update_view()
        self.changed.emit()

    def delete(self):
        index = self.editing
        self.cancel()
        if index is not None:
            self._plugin.sketcher.delete_feature(index)

    def title(self):
        if self.editing is None:
            return "Offset Plane"
        return f"Edit {(self.feature() or {}).get('name') or 'Plane'}"

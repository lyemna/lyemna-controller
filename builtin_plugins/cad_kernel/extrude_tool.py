# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Extrude: its values, for a new extrude (the finished sketch) or one
being edited (a double tap in the Browser).

Owned by the plugin (like the Sketcher and the EdgeTool), so the floating
panel in the 3D view (sketch_panel.ViewPanel, where the values are shown)
and the right column's toolbar and Browser (ribbon.CadModelPanel) share
it, and a theme change, which makes both panels again, keeps it.

While it is open the part is previewed with its values (plugin.set_draft).

Values (as CAD programs name them): Name; Operation (New Body, Join, Cut,
Intersect); Direction (One Side, Two Sides with Distance 2, Symmetric: the
distance on each side); Extent Type (Distance, To Object: up to a flat
face or an origin plane tapped in the view, or All: as far as the part
goes that way); Reverse Direction (flip); Body Name for a new body.
"""

from PySide6.QtCore import QObject, Signal

from . import sketch as sk
from .history import with_new

MODES = sk.EXTRUDE_MODES
DIRECTIONS = sk.EXTRUDE_DIRECTIONS
EXTENTS = sk.EXTRUDE_EXTENTS
DEFAULT_DISTANCE = 10.0
ARROW_KEY = "extrude"         # the view's drag arrow for Distance
ARROW2_KEY = "extrude2"       # side two's (Two Sides: Distance 2; Symmetric: Distance)
_KEYS = ("mode", "direction", "extent", "distance", "distance2", "flip", "name", "body", "to", "through")
# The form shows these again when they change (fields come and go).
_RESHOW = ("mode", "direction", "extent", "to")


def _defaults():
    return {"mode": "join", "direction": "one", "extent": "distance", "distance": DEFAULT_DISTANCE,
            "distance2": DEFAULT_DISTANCE, "flip": False, "name": "", "body": "", "to": None}


class ExtrudeTool(QObject):
    changed = Signal()          # opened, closed, or a value the form shows changed
    # An arrow being dragged moved a distance: the form updates its fields
    # in place (making it again on every move was slow); changed follows
    # on release.
    dragged = Signal()
    message = Signal(str)

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin
        self.active = False
        self.editing = None     # the model3d index being edited, or None: a new extrude
        self.values = _defaults()
        # While an arrow is dragged: the distance the preview part was built
        # with (the kernel builds again on release, not on every move), so
        # only the change shows see-through; None when not dragging.
        self._drag_from = None
        plugin.context.design.designChanged.connect(self._on_design_changed)
        # One tool at a time: a sketch started (New Sketch, Edit Sketch, a
        # double tap on a plane) closes the form.
        plugin.sketcher.changed.connect(self._on_sketcher_changed)

    def _on_sketcher_changed(self):
        if self._plugin.sketcher.state != "idle":
            self.cancel()

    def _model3d(self):
        return list((self._plugin.context.design.current() or {}).get("model3d", []))

    def feature(self):
        """The feature being edited, or None."""
        model3d = self._model3d()
        if self.editing is None or not 0 <= self.editing < len(model3d):
            return None
        return model3d[self.editing]

    def default_name(self):
        """ExtrudeN: the name a new extrude gets when none is typed."""
        return f"Extrude{sum(1 for f in self._model3d() if f.get('type') == 'extrude') + 1}"

    def needs_target(self):
        """To Object is set and no face is picked yet."""
        return self.active and self.values["extent"] == "to" and self.values["to"] is None

    # -- opening and closing -------------------------------------------------------

    def open_new(self):
        """Extrude on the toolbar: the finished sketch's values (the last
        extrude's operation, direction and sizes kept). The first extrude
        of an empty part can't cut: it joins (its first body)."""
        if self._plugin.sketcher.finished is None:
            self.message.emit("Extrude needs a sketch: New Sketch, draw closed shapes, Finish Sketch.")
            return False
        self.editing = None
        keep = {k: self.values[k] for k in ("mode", "direction", "extent", "distance", "distance2", "flip")}
        self.values = dict(_defaults(), **keep)
        if self.values["extent"] == "to":
            self.values["extent"] = "distance"      # the face picked last time was for that sketch
        history = getattr(self._plugin, "history", None)
        shown = self._model3d() if history is None else history.built(self._model3d())
        if not shown and self.values["mode"] in ("cut", "intersect"):
            self.values["mode"] = "join"
        self.active = True
        self.message.emit("Extrude: set the values (the 3D view shows the result), then OK.")
        self._update_draft()
        self.changed.emit()
        return True

    def edit(self, index):
        """Extrude `index` (a double tap in the Browser): its values."""
        model3d = self._model3d()
        if not 0 <= index < len(model3d) or model3d[index].get("type") != "extrude":
            return False
        o = sk.extrude_options(model3d[index])
        self.editing = index
        self.values = {k: o[k] for k in ("mode", "direction", "extent", "distance", "distance2", "flip",
                                         "name", "body", "to")}
        self.active = True
        self.message.emit(f"Editing feature {index + 1}: change the values, Edit Sketch, or Delete.")
        self._update_draft()
        self.changed.emit()
        return True

    def cancel(self):
        if not self.active:
            return
        self.active = False
        self.editing = None
        self._update_draft()
        self.changed.emit()

    def set_value(self, key, value):
        """A value typed or picked in the form. Operation, direction and
        extent change what the form shows, so it refreshes; a distance or a
        name doesn't, so typing isn't interrupted. "through" (Through all,
        before Extent Type) is extent All."""
        if key not in _KEYS:
            raise KeyError(key)
        if key == "through":
            key, value = "extent", "all" if value else "distance"
        if key == "mode" and value not in MODES:
            raise ValueError(f"unknown extrude operation {value!r}")
        if key == "direction" and value not in DIRECTIONS:
            raise ValueError(f"unknown extrude direction {value!r}")
        if key == "extent" and value not in EXTENTS:
            raise ValueError(f"unknown extrude extent {value!r}")
        if key in ("distance", "distance2"):
            value = float(value)
        elif key in ("name", "body"):
            value = sk.clean_name(value, "body name" if key == "body" else "name")
        elif key == "flip":
            value = bool(value)
        self.values[key] = value
        if key == "extent" and value == "to":
            self.values["direction"] = "one"        # up to an object: one side only
            if self.values["to"] is None:
                self.message.emit("To Object: tap a flat face of the part (or an origin plane) to "
                                  "extrude up to.")
        if key == "direction" and value != "one" and self.values["extent"] == "to":
            self.values["extent"] = "distance"
        self._update_draft()
        if key in _RESHOW:
            self.changed.emit()

    def pick_target(self, picked):
        """A tap in the 3D view while To Object is set: a flat face of the
        part, or an origin plane, is what the extrude goes up to. True when
        the tap was for it."""
        if not self.active or self.values["extent"] != "to" or picked is None:
            return False
        kind, what = picked
        if kind == "face":
            faces = self._plugin.faces
            face = faces[what] if 0 <= what < len(faces) else {}
            if not face.get("planar"):
                self.message.emit("To Object needs a flat face: tap another one.")
                return True
            target = {"origin": [float(c) for c in face["origin"]], "normal": [float(c) for c in face["normal"]]}
        elif kind == "plane":
            from .plane_tool import named_plane  # noqa: PLC0415

            found = named_plane(self._model3d(), what)
            if found is None:
                return False
            target = {"origin": [float(c) for c in found[0]], "normal": [float(c) for c in found[1]]}
        else:
            return False
        self.values["to"] = target
        self.message.emit("Object picked: the extrude goes up to its plane.")
        self._update_draft()
        self.changed.emit()
        return True

    def _options(self):
        v = self.values
        return {"direction": v["direction"], "extent": v["extent"], "distance2": v["distance2"],
                "to": v["to"], "name": v["name"], "body": v["body"]}

    def _pending_feature(self):
        """The extrude as the form sets it now, or None (no valid values)."""
        v = self.values
        try:
            if self.editing is not None:
                old = self.feature()
                if old is None:
                    return None
                sketch = sk.Sketch(old["plane"], old.get("sketch", []), old.get("dims", []), old.get("cons"))
                feature = sk.extrude_feature(sketch, v["distance"], v["mode"], flip=v["flip"], **self._options())
                if old.get("hidden"):
                    feature["hidden"] = True
                return feature
            finished = self._plugin.sketcher.finished
            if finished is None:
                return None
            return sk.extrude_feature(finished, v["distance"], v["mode"], flip=v["flip"], **self._options())
        except (ValueError, KeyError, TypeError):
            return None

    def _update_draft(self, arrow=True, build=True):
        """The preview: the features with this extrude as set now, or none.
        build False (an arrow being dragged): the blocks and arrows only,
        the preview part stays as it was built (the kernel is too slow to
        follow a drag); the change shows as a see-through block."""
        if build:
            self._drag_from = None
        feature = self._pending_feature() if self.active else None
        self._show_cut(feature)
        if arrow:
            self._show_arrow(feature)
        if not build:
            return
        set_draft = getattr(self._plugin, "set_draft", None)
        if set_draft is None:
            return
        if feature is None:
            set_draft(None)
            return
        draft = self._model3d()
        if self.editing is not None:
            draft[self.editing] = feature
        else:
            draft = with_new(self._plugin, draft, feature)
        set_draft(draft)

    def cut_preview(self, feature):
        """A cut's red block: (world rings, normal, length, start) as the
        worker sweeps it (into the part: against the normal, or along it
        flipped; two sides and symmetric both ways from the sketch; All:
        1.5 x the part's size), or None for the other operations and To
        Object (the kernel works out where it stops; the preview build
        shows it)."""
        if feature is None or feature.get("mode") != "cut":
            return None
        o = sk.extrude_options(feature)
        if o["extent"] == "to" or o["direction"] != "one":
            return None         # two sides: side_blocks, in their own colours
        try:
            sketch = sk.Sketch(feature["plane"], feature.get("sketch", []), feature.get("dims", []),
                               feature.get("cons"))
        except (KeyError, TypeError, ValueError):
            return None
        plane = sketch.plane
        rings = [([sk.to_world(plane, p) for p in ring], hole) for ring, hole in sk.fill_rings(sketch)]
        if o["extent"] == "all":
            size = getattr(self._plugin, "part_size", None)
            far = near = (size() if size is not None else 100.0) * 1.5
        elif o["direction"] == "two":
            far, near = o["distance"], o["distance2"]
        else:
            far = o["distance"]
            near = far if o["direction"] == "symmetric" else 0.0
        if o["direction"] == "one":
            near = 0.0
        # Into the part (against the normal), or along it flipped: from
        # `near` behind the sketch to `far` ahead of it, that way.
        side = 1.0 if feature.get("flip") else -1.0
        return rings, plane["normal"], side * (far + near), -side * near

    def arrow(self, feature):
        """The drag arrow for Distance: (base, direction, value, length):
        from the middle of the profiles, the way the extrude goes, or None
        (another extent)."""
        if feature is None:
            return None
        o = sk.extrude_options(feature)
        if o["extent"] != "distance":
            return None
        try:
            sketch = sk.Sketch(feature["plane"], feature.get("sketch", []), feature.get("dims", []),
                               feature.get("cons"))
            rings = sk.fill_rings(sketch)
        except (KeyError, TypeError, ValueError):
            return None
        points = [p for ring, hole in rings if not hole for p in ring]
        if not points:
            return None
        middle = (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))
        outward = -1.0 if o["flip"] else 1.0
        side = -outward if o["mode"] in ("cut", "intersect") else outward
        direction = [side * c for c in sketch.plane["normal"]]
        size = getattr(self._plugin, "part_size", None)
        length = max(8.0, 0.2 * (size() if size is not None else 100.0))
        return list(sk.to_world(sketch.plane, middle)), direction, o["distance"], length

    def arrow2(self, feature):
        """Side two's drag arrow (Two Sides, Symmetric with a Distance
        extent): (base, direction, value, length), the other way from the
        first, its value Distance 2 (Symmetric: Distance), or None."""
        first = self.arrow(feature)
        if first is None:
            return None
        o = sk.extrude_options(feature)
        if o["direction"] == "one":
            return None
        base, direction, value, length = first
        return base, [-c for c in direction], o["distance2"] if o["direction"] == "two" else value, length

    def _show_arrow(self, feature):
        from cnc_ui.theme import CAD_SIDE_TWO_COLOR  # noqa: PLC0415

        view_of = getattr(self._plugin, "design_view", None)
        view = view_of() if view_of is not None else None
        if view is None or not hasattr(view, "set_drag_arrow"):
            return
        arrow = self.arrow(feature) if self.active else None
        if arrow is None:
            view.set_drag_arrow(None)
            return
        view.set_drag_arrow(ARROW_KEY, *arrow)
        # Side two's arrow in side two's colour (its block's).
        second = self.arrow2(feature)
        if second is None:
            view.set_drag_arrow(ARROW2_KEY)
        else:
            view.set_drag_arrow(ARROW2_KEY, *second, color=CAD_SIDE_TWO_COLOR)

    def drag_distance(self, value):
        """The arrow dragged: the distance (at least 0.01 mm; dragged past
        the sketch, Reverse Direction instead). The preview part is built
        again on release (end_drag)."""
        if self._drag_from is None:
            self._drag_from = self._built()
        self.values["distance"] = max(0.01, min(5000.0, float(value)))
        # Symmetric: side two's arrow follows (the same distance).
        self._update_draft(arrow=self.values["direction"] == "symmetric", build=False)
        self.dragged.emit()

    def drag_distance2(self, value):
        """Side two's arrow dragged: Distance 2 (Two Sides) or the distance
        of both sides (Symmetric, the first arrow follows)."""
        value = max(0.01, min(5000.0, float(value)))
        symmetric = self.values["direction"] == "symmetric"
        if self._drag_from is None:
            self._drag_from = self._built()
        self.values["distance" if symmetric else "distance2"] = value
        self._update_draft(arrow=symmetric, build=False)
        self.dragged.emit()

    def _built(self):
        """(Distance, Distance 2) the preview part was built with: where a
        drag's see-through change starts."""
        return self.values["distance"], self.values["distance2"]

    def end_drag(self):
        """An arrow let go: the preview part is built with the new value."""
        if self._drag_from is not None and self.active:
            self._update_draft()
            self.changed.emit()
        self._drag_from = None

    def side_blocks(self, feature):
        """See-through blocks over the preview part: [(world rings, normal,
        length, start, colour)], or [].

        Join / New Body: the new extrude solid over the white part (side
        1, Distance: CAD_SIDE_ONE_SOLID_COLOR; side 2, Distance 2 or
        Symmetric's Distance: CAD_SIDE_TWO_SOLID_COLOR; opacity 1), as
        built; while an arrow is dragged, the change on each side on top,
        see-through in the side's bright colour (CAD_SIDE_ONE_COLOR /
        CAD_SIDE_TWO_COLOR, as its arrow) when longer; when shorter (the
        arrow inside the extrude), the solid block just ends at the
        arrow, so what goes shows as the white preview part, as it will
        after the rebuild (one colour for it, not grey then white).
        Cut, Two Sides / Symmetric: each side's whole block in its colour
        (it shows material that is gone, not laid over the part); One
        Side's cut has its red block instead (cut_preview)."""
        from cnc_ui.theme import (  # noqa: PLC0415
            CAD_SIDE_ONE_COLOR,
            CAD_SIDE_ONE_SOLID_COLOR,
            CAD_SIDE_TWO_COLOR,
            CAD_SIDE_TWO_SOLID_COLOR,
        )

        if feature is None:
            return []
        o = sk.extrude_options(feature)
        cut = o["mode"] == "cut"
        if o["extent"] == "to" or (o["direction"] == "one" and cut):
            return []
        try:
            sketch = sk.Sketch(feature["plane"], feature.get("sketch", []), feature.get("dims", []),
                               feature.get("cons"))
        except (KeyError, TypeError, ValueError):
            return []
        rings = [([sk.to_world(sketch.plane, p) for p in ring], hole) for ring, hole in sk.fill_rings(sketch)]
        if o["extent"] == "all":
            size = getattr(self._plugin, "part_size", None)
            one = two = (size() if size is not None else 100.0) * 1.5
        else:
            one = o["distance"]
            two = o["distance2"] if o["direction"] == "two" else o["distance"]
        outward = -1.0 if o["flip"] else 1.0
        side = -outward if o["mode"] in ("cut", "intersect") else outward
        normal = sketch.plane["normal"]
        if cut:
            return [(rings, normal, side * one, 0.0, CAD_SIDE_ONE_COLOR),
                    (rings, normal, -side * two, 0.0, CAD_SIDE_TWO_COLOR)]
        dragged = self._drag_from is not None and o["extent"] == "distance"
        built_one, built_two = self._drag_from if dragged else (one, two)
        if o["direction"] == "symmetric":
            built_two = built_one
        sides = [(side, built_one, one, CAD_SIDE_ONE_COLOR, CAD_SIDE_ONE_SOLID_COLOR)]
        if o["direction"] != "one":
            sides.append((-side, built_two, two, CAD_SIDE_TWO_COLOR, CAD_SIDE_TWO_SOLID_COLOR))
        # Solid first (as built), then the drag's see-through changes. Not
        # for Intersect: the result is only part of the extrude, which a
        # solid block would hide.
        blocks = [] if o["mode"] == "intersect" else \
            [(rings, normal, way * min(built, now), 0.0, solid, 1.0) for way, built, now, _color, solid in sides]
        for way, built, now, color, _solid in sides:
            if dragged and now > built + 1e-9:
                blocks.append((rings, normal, way * (now - built), way * built, color))
        return blocks

    def _show_cut(self, feature):
        view_of = getattr(self._plugin, "design_view", None)
        view = view_of() if view_of is not None else None
        if view is None or not hasattr(view, "set_cut_preview"):
            return
        preview = self.cut_preview(feature)
        if preview is None:
            view.set_cut_preview([], None, 0.0)
        else:
            view.set_cut_preview(*preview)
        if hasattr(view, "set_side_previews"):
            view.set_side_previews(self.side_blocks(feature) if self.active else [])

    # -- actions ---------------------------------------------------------------------

    def apply(self):
        """OK: add the extrude, or update the one being edited (one Undo
        step each); ValueError when it can't be."""
        v = self.values
        if self.needs_target():
            raise ValueError("To Object: tap a flat face of the part to extrude up to.")
        sketcher = self._plugin.sketcher
        options = self._options()
        if not options["name"] and self.editing is None:
            options["name"] = self.default_name()
        if self.editing is not None:
            if self.feature() is None:
                raise ValueError("That feature is gone (Undo?).")
            sketcher.update_extrude(self.editing, v["distance"], v["mode"], flip=v["flip"], **options)
        else:
            sketcher.extrude(v["distance"], v["mode"], flip=v["flip"], **options)
        self.active = False
        self.editing = None
        self._update_draft()
        self.changed.emit()

    def edit_sketch(self):
        """Edit Sketch: the edited extrude's sketch opens again."""
        index = self.editing
        self.active = False
        self.editing = None
        self._update_draft()
        self.changed.emit()
        if index is not None:
            self._plugin.sketcher.edit_sketch(index)

    def delete(self):
        """Delete: the edited extrude goes (Undo brings it back)."""
        index = self.editing
        self.active = False
        self.editing = None
        self._update_draft()
        self.changed.emit()
        if index is not None:
            self._plugin.sketcher.delete_feature(index)

    def title(self):
        if self.editing is None:
            return "Extrude"
        feature = self.feature() or {}
        if feature.get("name"):
            return f"Edit {feature['name']}"
        number = sum(1 for f in self._model3d()[: self.editing + 1] if f.get("type") == "extrude")
        return f"Edit Extrude{number}"

    def _on_design_changed(self, _design):
        # An Undo or a delete: the edited feature may be gone or moved.
        if self.active and self.editing is not None:
            feature = self.feature()
            if feature is None or feature.get("type") != "extrude":
                self.cancel()

    def describe_new(self):
        """What OK adds, for the form's hint."""
        finished = self._plugin.sketcher.finished
        if finished is None:
            return ""
        loops, _holes, _open = finished.profiles()
        return f"{len(loops)} closed profile{'s' if len(loops) != 1 else ''}"

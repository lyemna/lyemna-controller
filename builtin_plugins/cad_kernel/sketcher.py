# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Sketching with the mouse: the link between the 3D view (clicks on the
sketch plane), the sketch (sketch.py) and the CAD panel (ribbon.py).

Owned by the plugin (it outlives a theme rebuild); the current view and
panel attach to it. Flow:

1. New Sketch: the origin planes show and light up under the mouse, as do
   the part's faces (the view's face mode).
2. An origin plane (XY, XZ, YZ) or a flat face picked: the sketch's plane
   is that (sketch.plane_basis); the view looks straight at it; the Line
   tool is on. The cursor shows its (u, v) next to it.
3. Tools, each point snapped to the sketch's points (ends, corners,
   middles, centres; 12 px) or else to the grid:
   - Line: click, click, ... (a chain; it ends on its first point, or when
     another tool is picked);
   - Rectangle: two corners; Circle: centre, then a point on it;
   - Arc, three ways (the panel): 3 points (start, end, then a point on
     the arc; the default), centre (centre, start, end, counterclockwise)
     or tangent (an end of a line or arc, then the arc's end: it carries
     on along that shape, joined and tangent to it).
   The last entity's values can then be typed in the panel.
   Dimension: tap a shape (a line's length, a rectangle side's width or
   height, a circle's diameter, an arc's radius) or two points (the
   distance between them), type the value: the sketch changes so it holds
   (constraints.py), and keeps holding. Tap a dimension to change or
   delete it. A new dimension follows the pointer while the press lasts
   (drag it out from the shape), is placed on release, and only then its
   value box opens (sketch_panel.DimensionPopup). A press on a dimension
   (its text or its line, with Select or Dimension; its text with any
   tool) selects it and a drag moves it; a double tap opens its value.
   Keys: Enter applies the value, Esc cancels, Backspace / Delete deletes
   the selected dimension (or shape).
   Constraint (the panel picks which: coincident, horizontal, vertical,
   parallel, perpendicular, tangent, equal, midpoint, concentric,
   collinear, symmetric, fix): tap what it binds (sketch.build_constraint
   says what fits, the picks light up); once enough, it is added and the
   sketch moves so it holds (what was tapped first stays). Each one shows
   as a small badge by the shapes (sketch.constraint_marks): Select or
   Constraint taps a badge to select it (its shapes light up), Backspace
   or the panel's Delete removes it. Select and Dimension light up what
   is under the pointer (CAD_PLANE_HOVER_COLOR); what is selected is
   drawn in CAD_SKETCH_SELECTED_COLOR.
   Select: a tap picks a point (drag it to move it), a shape, a
   dimension or a constraint badge. A press on empty space and a drag
   draws a box: dragged left to right (solid green, a window) it selects
   the shapes wholly inside it; right to left (dashed green, crossing)
   every shape it touches. What it would take lights up while dragging.
   Several shapes selected: Delete removes them all, and the panel turns
   them into construction lines or back.
   Modify and Pattern (sketch_ops.py): Mirror, Circular and Rectangular
   patterns and Offset pick shapes (tap to add or drop one; a selection
   made with Select comes along), then what they need (Mirror: a straight
   line; Circular: a centre point), with their values in the panel; an
   orange preview shows the result and OK adds it. Fillet and Chamfer pick
   corners with no mode to choose: the pointer near a corner lights that
   corner, on a line or a rectangle all of its shape's corners; a tap
   takes them (or drops them, when all are picked already); a drag from
   empty space draws a box, left to right the corners inside it, right
   to left also every corner of the shapes it touches. OK rounds them
   all at the panel's size.
   Trim (scissors pointer): the piece of a shape between the crossings
   with the other shapes either side of the pointer lights up red; a tap
   removes it (sketch.trim). A press and a drag draws a green stroke: every
   piece it crosses lights up, and goes when the button is let go. Ends
   that touch nothing (an open profile) show as orange rings.
4. Finish Sketch keeps the sketch for Extrude (Model toolbar). When the
   sketch is an existing extrude's (Edit, then Edit Sketch), Finish
   Sketch updates that feature instead.
5. Extrude: Join / Cut, distance, through all, flip -> a 3D feature, added
   to the design's model3d (context.design.set_model3d: one Undo step).
"""

import copy
import math

from PySide6.QtCore import QObject, Signal

from . import sketch as sk
from . import sketch_ops as ops
from .history import with_new

SNAP_PIXELS = 12
# Undo steps kept while sketching (each a copy of the sketch).
MAX_SKETCH_UNDO = 100
# Construction lines are dashed (as in CAD programs): dash and gap in
# screen pixels, so they read the same at any zoom.
DASH_PIXELS = 8
GAP_PIXELS = 5
# The origin planes: name -> normal (the sketch looks at it from that side).
# XZ is seen from the front (-Y), so u = X and v = Z.
ORIGIN_PLANES = sk.ORIGIN_PLANES     # (sketch.py: shared with design_nodes)
OP_TOOLS = ("offset", "sketch_fillet", "sketch_chamfer", "mirror", "circular", "rectangular")
# Tools that pick corners (Fillet / Chamfer), then round them all at OK.
CORNER_TOOLS = ("sketch_fillet", "sketch_chamfer")
# What one tap takes with them. "auto" (the panel's only one): what the
# pointer is on decides - a corner near it, else the whole shape of the
# line under it - lit before the tap; a drag from empty space draws a box.
# The others stay for scripts and tests.
CORNER_MODES = (("auto", "Auto"), ("corner", "Corner"), ("shape", "Shape"), ("all", "All"))
_CORNER_HINTS = {"auto": "tap a corner or a shape, or drag a box", "corner": "tap the corners",
                 "shape": "tap a shape: all its corners", "all": "tap the sketch: every corner"}
TOOLS = ("select", "line", "rectangle", "circle", "arc", "spline", "xline", "project", "trim") + OP_TOOLS + \
    ("dimension", "constraint")
_PROJECT_HINT = ("Project: tap an edge of the part or a line of another sketch, or tap inside a shape (a "
                 "rectangle, a face's outline) to take it whole: it is added here, seen straight on, and fixed.")
_SPLINE_HINT = ("Spline: click each point it passes through; click the first point again to close it, "
                "or click the last one twice to end it open.")
_OP_HINTS = {"offset": "Offset: tap the shapes (a chain of lines and arcs, a rectangle, a circle), set the "
                       "distance, then OK.",
             "sketch_fillet": "Fillet: tap a corner or a shape, or drag a box.",
             "sketch_chamfer": "Chamfer: tap a corner or a shape, or drag a box.",
             "mirror": "Mirror: tap the shapes, then Mirror line and tap a straight line; OK.",
             "circular": "Circular pattern: tap the shapes, then Centre point and tap the centre; OK.",
             "rectangular": "Rectangular pattern: tap the shapes, set the counts and spacings; OK."}


def _new_op():
    """A Modify / Pattern tool's picks: the shapes, what is being picked
    now, the mirror line ([entity, part]), the pattern's centre and the
    corners Fillet / Chamfer round ((u, v) points)."""
    return {"objects": [], "pick": "objects", "line": None, "centre": None, "corners": []}
_OPEN_END_PIXELS = 6         # px: the ring round an end that touches nothing
_BADGE_PIXELS = 7       # a constraint badge's half width
# Rectangle: two opposite corners, the centre then a corner, or three
# points (one side at any angle, then the height: four lines).
RECT_MODES = ("corner", "centre", "3point")
LINE_MODES = ("line", "midpoint")
CIRCLE_MODES = ("centre", "2point", "3point")
XLINE_MODES = ("2point", "horizontal", "vertical", "parallel", "perpendicular")
ARC_MODES = ("3point", "centre", "tangent")
_LINE_HINTS = {"line": "Line: click the start, then each next point.",
               "midpoint": "Midpoint line: click the middle, then an end."}
_RECT_HINTS = {"corner": "Rectangle: click two opposite corners.",
               "centre": "Centre rectangle: click the centre, then a corner.",
               "3point": "3-point rectangle: click two corners of a side, then the height."}
_CIRCLE_HINTS = {"centre": "Circle: click the centre, then a point on the circle.",
                 "2point": "2-point circle: click the two ends of a diameter.",
                 "3point": "3-point circle: click three points on the circle."}
_XLINE_HINTS = {"2point": "X-Line: click two points it passes through.",
                "horizontal": "Horizontal X-Line: click a point it passes through.",
                "vertical": "Vertical X-Line: click a point it passes through.",
                "parallel": "Parallel X-Line: tap a straight line, then a point it passes through.",
                "perpendicular": "Perpendicular X-Line: tap a straight line, then a point it passes through."}
_ARC_HINTS = {"3point": "Arc: click the start, the end, then a point on the arc.",
              "centre": "Arc: click the centre, the start, then the end (counterclockwise).",
              "tangent": "Tangent arc: click the end of a line or an arc, then the arc's end."}


class Sketcher(QObject):
    changed = Signal()          # sketch, tool or state changed: refresh the panel
    message = Signal(str)       # a hint or a problem, for the panel
    # Finish Sketch left a sketch with closed profiles: the Extrude card opens
    # (from either Finish Sketch, the right column's or the 3D view panel's).

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin
        self._view = None
        self.state = "idle"          # idle, picking, sketching
        self.sketch = None           # the sketch being drawn, or finished (for Extrude)
        self.finished = None         # a finished sketch waiting for Extrude
        # Undo / Redo while sketching: the sketch as it was before each
        # change (sketch.to_dict copies), the ones Undo took back, and the
        # sketch as last recorded. Kept per sketch: a new one starts empty.
        self._past, self._future = [], []
        self._recorded = None
        self._recorded_sketch = None
        self._restoring = False
        self.changed.connect(self._record_history)
        self.tool = "line"
        self.grid_step = 1.0
        self._points = []            # the current entity's clicked points
        self._chain_start = None
        self._mouse = None
        self._snap = None
        self.last_index = None       # the last entity, for typed values
        # Dimension tool: the first point tapped, the dimension waiting for
        # its value, or the index of the existing one being changed.
        self.dim_first = None
        self.dim_pending = None
        self.dim_index = None
        # Dimension new shapes: a shape just drawn asks for its sizes one
        # after another in the value box (a rectangle's width, then its
        # height); Enter sets one and opens the next, Esc stops. The sizes
        # still to ask ((entity, side), ...) and whether the open one came
        # from here (a tap elsewhere drops it, so drawing goes on).
        self.auto_dims = True
        self._dim_queue = []
        self._dim_auto = False
        # A centre rectangle's centre: its sizes keep it there (a typed
        # width otherwise grows from the first corner).
        self._dim_centre = None
        self.editing = None          # the model3d index whose sketch this is, or None
        # Select tool: ("point", [entity, name]), ("entity", index) or
        # ("dim", index), and the point being dragged.
        self.selected = None
        self._drag = None
        # Select: a box being dragged from empty space, (start, end) in
        # (u, v), or None. Several shapes selected: ("entities", [i, ...]).
        self._box = None
        # A dimension being dragged to a new place: its index or "pending"
        # (the new one waiting for its value), where the press was, and
        # whether it has moved yet.
        self._dim_drag = None
        self._dim_press = None
        self._dim_moved = False
        # The new dimension follows the pointer until the button is let go;
        # its value box waits for that.
        self.dim_placing = False
        # What is under the pointer (as `selected`, or ("dim", "pending")).
        self.hover = None
        # Trim: the stroke being dragged (sketch points), the pieces that
        # would go (polylines), and the open ends, kept per sketch content.
        self._trim_stroke = None
        self._trim_hover = []
        self._stroke_hits = []           # (point, target) the stroke crossed so far
        self._stroke_seen = set()
        self._stroke_done = 0            # stroke points already asked about
        self._open_ends = (None, [])
        self._fills = (None, [])
        # Constraint tool: the kind (sketch.CONSTRAINT_NAMES) and what has
        # been tapped for it so far (sketch.constraint_pick's).
        self.con_kind = "coincident"
        self.con_picks = []
        self.show_cons = True
        # The sketch panel's options (in the 3D view).
        self.rect_mode = "corner"
        self.arc_mode = "3point"
        self.line_mode = "line"
        self.circle_mode = "centre"
        self.xline_mode = "2point"
        # Parallel / perpendicular X-Line: the line picked first ([entity,
        # part]) and its direction.
        self._xline_ref = None
        self.op = _new_op()
        # Fillet / Chamfer: what a tap takes (CORNER_MODES, kept between
        # uses), whether it drops instead of adding, and the corners it
        # would take under the pointer.
        self.corner_mode = "auto"
        self.corner_removing = False
        self._corner_hover = []
        self.op_values = {"distance": 2.0, "flip": False, "radius": 2.0, "chamfer": 2.0, "count": 6, "angle": 360.0,
                          "nx": 3, "dx": 20.0, "ny": 1, "dy": 20.0}
        # Tangent arc: the end it starts from ([entity, name]) and the
        # direction it leaves in.
        self._tangent = None
        self.construction = False    # new shapes are construction geometry
        self.show_dims = True
        self.show_points = True
        self.snap_on = True
        # New Sketch: the plane is moved this far (mm) along its normal from
        # the origin plane or face picked (an offset construction plane).
        self.plane_offset = 0.0
        # Project: the part's edges and the other sketches' shapes seen on
        # this sketch's plane (worked out once per sketch), and the one
        # under the pointer.
        self._project_curves = None
        self._project_loops = []
        self._project_hover = None

    # -- the view -------------------------------------------------------------

    def attach_view(self, view):
        """The current 3D view (made again after a theme change)."""
        self._view = view
        view.constructionKeyPressed.connect(self.toggle_construction)
        view.facePicked.connect(self._on_face)
        view.planeChosen.connect(self._on_origin_plane)
        view.planeDoubleClicked.connect(self.sketch_on_plane)
        view.faceDoubleClicked.connect(self.sketch_on_face)
        view.sketchZoomChanged.connect(self._redraw)
        view.planePressed.connect(self._on_press)
        view.planeMoved.connect(self._on_move)
        view.planeReleased.connect(self._on_release)
        view.sketchDoubleClicked.connect(self._on_double)
        view.sketchDeletePressed.connect(self.delete_key)
        self._show_finished()
        if self.state == "picking":
            view.set_input_mode("face")
        elif self.state == "sketching":
            self._begin_view()

    def detach_view(self, view):
        if self._view is view:
            self._view = None

    # -- states ---------------------------------------------------------------

    def new_sketch(self):
        if self._view is None:
            return
        # A plane or a flat face already selected: sketch on it at once.
        picked = self._view.selection() if hasattr(self._view, "selection") else None
        if picked is not None and picked[0] == "plane":
            self._view.clear_selection()
            self.sketch_on_plane(picked[1])
            return
        if picked is not None and picked[0] == "face":
            faces = self._plugin.faces
            if 0 <= picked[1] < len(faces) and faces[picked[1]].get("planar"):
                self._view.clear_selection()
                self.sketch_on_face(picked[1])
                return
        self.cancel_entity()
        self.state = "picking"
        self.sketch = None
        self.plane_offset = 0.0
        self._view.set_input_mode("face")
        self.message.emit("Pick a plane (XY, XZ, YZ) or a flat face of the part to sketch on.")
        self.changed.emit()

    def _named_plane(self, name):
        """(origin, normal) of an origin plane or a construction plane
        ("C<index>"), or None."""
        from .plane_tool import named_plane  # noqa: PLC0415

        found = named_plane(self._model3d(), name)
        return (found[0], found[1]) if found is not None else None

    def sketch_on_plane(self, name):
        """A double click on an origin plane (or a construction plane): New
        Sketch and that plane in one go."""
        found = self._named_plane(name)
        if self.state == "sketching" or found is None:
            return
        self._leave_other_tools()
        self._start(sk.plane_basis(*found))

    def sketch_on_face(self, index):
        """A double click on a face of the part: sketch on it if it's flat."""
        if self.state == "sketching":
            return
        faces = self._plugin.faces
        face = faces[index] if 0 <= index < len(faces) else None
        if not face or not face.get("planar"):
            self.message.emit("That face isn't flat: double-click a flat face to sketch on it.")
            return
        self._leave_other_tools()
        self._start(sk.plane_basis(face["origin"], face["normal"]))

    def _leave_other_tools(self):
        # One tool at a time: a fillet / chamfer pick in progress ends.
        edge_tool = getattr(self._plugin, "edge_tool", None)
        if edge_tool is not None:
            edge_tool.cancel()
        plane_tool = getattr(self._plugin, "plane_tool", None)
        if plane_tool is not None:
            plane_tool.cancel()
        self.cancel_entity()

    def _on_face(self, index):
        if self.state != "picking":
            return
        faces = self._plugin.faces
        face = faces[index] if 0 <= index < len(faces) else None
        if not face or not face.get("planar"):
            self.message.emit("That face isn't flat: tap a flat face.")
            return
        self._start(self._offset_plane(face["origin"], face["normal"]))

    def _on_origin_plane(self, name):
        found = self._named_plane(name)
        if self.state != "picking" or found is None:
            return
        self._start(self._offset_plane(*found))

    def choose_plane(self, name):
        """The New Sketch panel's XY / XZ / YZ button: that origin plane
        (moved by the panel's offset)."""
        if self.state != "picking" or name not in ORIGIN_PLANES:
            return
        self._start(self._offset_plane((0.0, 0.0, 0.0), ORIGIN_PLANES[name]))

    def set_plane_offset(self, value):
        """The New Sketch panel's Offset (mm, either way along the normal)."""
        value = float(value)
        if not abs(value) <= 5000.0:
            raise ValueError("The offset must be -5000 to 5000 mm.")
        self.plane_offset = value

    def _offset_plane(self, origin, normal):
        """The sketch plane on `origin` / `normal`, moved plane_offset mm
        along the normal."""
        n = sk._unit(normal)
        moved = [float(origin[k]) + self.plane_offset * n[k] for k in range(3)]
        return sk.plane_basis(moved, n)

    def _start(self, plane, sketch=None, editing=None):
        self._project_curves = None
        self._project_hover = None
        self.sketch = sketch if sketch is not None else sk.Sketch(plane)
        self.editing = editing
        self.last_index = None
        self.state = "sketching"
        self.tool = "line"
        self._begin_view()
        self._show_finished()   # the sketch being drawn replaces it
        self.message.emit("Line: click the start, then each next point.")
        self.changed.emit()

    def _begin_view(self):
        if self._view is not None and self.sketch is not None:
            self._view.begin_sketch(self.sketch.plane, self._plugin.part_size())
            self._redraw()

    def finish_sketch(self):
        """Back to the Model toolbar; the sketch waits for Extrude (or, when
        editing a feature's sketch, that feature is updated)."""
        self._finish_spline()
        self.cancel_entity()
        if self.editing is not None:
            self._finish_edit()
            return
        if self.sketch is not None and self.sketch.entities:
            self.finished = self.sketch
            loops, _holes, open_count = self.finished.profiles()
            if loops:
                note = f" ({open_count} open line(s) left out)" if open_count else ""
                self.message.emit(f"Sketch ready: {len(loops)} closed profile(s){note}. Tap Extrude.")
            else:
                self.message.emit("The sketch has no closed profile: Extrude needs a rectangle, "
                                  "a circle or lines that close up.")
        self._leave()

    def cancel(self):
        self.cancel_entity()
        self.sketch = None
        self.editing = None
        self._leave()

    # -- editing a feature -------------------------------------------------------

    def _model3d(self):
        return list((self._plugin.context.design.current() or {}).get("model3d", []))

    def edit_sketch(self, index):
        """Open the sketch of extrude `index` again, with its dimensions."""
        model3d = self._model3d()
        feature = model3d[index] if 0 <= index < len(model3d) else None
        if not feature or feature.get("type") != "extrude" or not feature.get("sketch"):
            self.message.emit("This feature has no sketch to edit.")
            return False
        try:
            sketch = sk.Sketch(feature["plane"], feature["sketch"], feature.get("dims", []), feature.get("cons"))
        except (ValueError, KeyError, TypeError) as exc:
            self.message.emit(f"Its sketch can't be opened: {exc}")
            return False
        self._leave_other_tools()
        history = getattr(self._plugin, "history", None)
        if history is not None:
            history.reveal(index)
        self.finished = None
        self._start(sketch.plane, sketch, editing=index)
        self.message.emit(f"Editing the sketch of feature {index + 1}: change it, then Finish Sketch.")
        return True

    def reopen_finished(self):
        """Open the finished sketch (waiting for Extrude) again to change
        it: a double tap on it in the Browser."""
        sketch = self.finished
        if sketch is None or self.state != "idle":
            return False
        self._leave_other_tools()
        self.finished = None
        self._start(sketch.plane, sketch)
        self.message.emit("Sketch opened again: change it, then Finish Sketch.")
        return True

    def set_suppressed(self, index, suppressed):
        """Suppress feature `index` (the part is built without it, as in
        CAD programs; saved with the design, one Undo step), or bring it
        back. The worker skips a feature whose "hidden" is true."""
        model3d = self._model3d()
        if not 0 <= index < len(model3d):
            return
        feature = dict(model3d[index])
        if suppressed:
            feature["hidden"] = True
        else:
            feature.pop("hidden", None)
        model3d[index] = feature
        self._plugin.context.design.set_model3d(model3d)
        verb = "Suppressed" if suppressed else "Back"
        self.message.emit(f"{verb}: {sk.describe(feature)}.")
        self.changed.emit()

    def _finish_edit(self):
        index = self.editing
        model3d = self._model3d()
        if not 0 <= index < len(model3d):
            self.message.emit("That feature is gone (Undo?): the sketch was not kept.")
            self.cancel()
            return
        old = model3d[index]
        try:
            o = sk.extrude_options(old)
            feature = sk.extrude_feature(self.sketch, o["distance"], o["mode"], flip=o["flip"],
                                         direction=o["direction"], extent=o["extent"],
                                         distance2=o["distance2"], to=o["to"], name=o["name"], body=o["body"])
        except ValueError as exc:
            self.message.emit(str(exc))
            return  # stays open, to fix
        if old.get("hidden"):
            feature["hidden"] = True
        model3d[index] = feature
        self._plugin.context.design.set_model3d(model3d)
        self.message.emit(f"Updated: {index + 1}. {sk.describe(feature)}.")
        self.sketch = None
        self.editing = None
        self._leave()

    def update_extrude(self, index, distance, mode, through=False, flip=False, **options):
        """New values for extrude `index` (its sketch kept); ValueError.
        `options`: sketch.extrude_feature's direction, extent, distance2,
        to, name, body."""
        model3d = self._model3d()
        old = model3d[index]
        sketch = sk.Sketch(old["plane"], old.get("sketch", []), old.get("dims", []), old.get("cons"))
        feature = sk.extrude_feature(sketch, distance, mode, through, flip, **options)
        if old.get("hidden"):
            feature["hidden"] = True
        model3d[index] = feature
        self._plugin.context.design.set_model3d(model3d)
        self.message.emit(f"Updated: {index + 1}. {sk.describe(feature)}.")
        self.changed.emit()

    def _leave(self):
        self.state = "idle"
        self.sketch = None
        self._set_cursor(None)
        if self._view is not None:
            self._view.end_sketch()
        self._show_finished()
        self.changed.emit()

    def _show_finished(self):
        """The finished sketch waiting for Extrude, in the 3D view (its
        lines and the blue fill of its closed profiles), so it stays in
        sight after Finish Sketch; gone once extruded, or while sketching."""
        view = self._view
        if view is None or not hasattr(view, "set_finished_sketch"):
            return
        sketch = self.finished
        if sketch is None or self.state == "sketching":
            view.set_finished_sketch([], [], [])
            return
        plane = sketch.plane

        def world(points):
            return [sk.to_world(plane, p, 0.03) for p in points]

        lines = [world(_polyline(e)) for e in sketch.entities if not e.get("construction")]
        # Seen in perspective here (no pixel scale): dashes sized from the
        # sketch, about 60 along its width.
        keys = sketch.key_points()
        span = max((max(k[i] for k in keys) - min(k[i] for k in keys) for i in (0, 1)), default=0.0) if keys else 0.0
        dash = max(span, 1.0) / 60
        guides = [world(d) for e in sketch.entities if e.get("construction")
                  for d in dashed(_polyline(e), dash, dash * 0.6)]
        fills = [(world(ring), hole) for ring, hole in sk.fill_rings(sketch)]
        view.set_finished_sketch(lines, guides, fills)

    def set_tool(self, tool):
        if tool not in TOOLS:
            return
        # Shapes selected with Select carry over to a Modify / Pattern tool.
        carried = self.selected_entities() if self.sketch is not None else []
        self._finish_spline()       # a spline being drawn is kept, open
        self.cancel_entity()
        self.selected = None
        self._drag = None
        self.hover = None
        self.tool = tool
        self._corner_hover = []
        self.corner_removing = False
        self._set_cursor(tool)
        if tool in OP_TOOLS and tool not in CORNER_TOOLS:
            self.op["objects"] = list(carried)
            if carried and tool in ("mirror", "circular"):
                self.op["pick"] = "line" if tool == "mirror" else "centre"
        hints = {"select": "",   # no help text: Select is the resting tool
                 "line": _LINE_HINTS[self.line_mode],
                 "rectangle": _RECT_HINTS[self.rect_mode],
                 "circle": _CIRCLE_HINTS[self.circle_mode],
                 "arc": _ARC_HINTS[self.arc_mode],
                 "spline": _SPLINE_HINT,
                 "project": _PROJECT_HINT,
                 "xline": _XLINE_HINTS[self.xline_mode],
                 **_OP_HINTS,
                 "trim": "Trim: tap a piece to remove it, or drag across pieces.",
                 "dimension": "Dimension: press a shape (or a second point) and drag the dimension "
                              "out, let go to place it, then type its value. Drag a dimension to move "
                              "it; double tap it to change it.",
                 "constraint": sk.CONSTRAINT_HINTS[self.con_kind]}
        self.message.emit(hints[tool])
        self.changed.emit()

    def escape(self):
        """Esc while sketching: drop the shape being drawn (a line chain's
        next segment, a rectangle's second corner, a dimension being
        placed), keeping the tool; with nothing in progress, leave the
        tool for Select. The shapes already drawn and the sketch stay. With
        Select, Esc clears the selection.
        Picking a plane for New Sketch: stop picking."""
        if self.state == "picking":
            self.cancel()
            self.message.emit("New Sketch cancelled.")
            return True
        if self.state == "sketching" and self.selected is not None:
            self.selected = self._drag = None
            self._redraw()
            self.changed.emit()
            return True
        if self.state != "sketching":
            # Selecting: Esc clears the selection.
            if self._view is not None and hasattr(self._view, "selection") and self._view.selection():
                self._view.clear_selection()
                return True
            return False
        if self._dim_auto:
            self.cancel_dimension()
            return True
        busy = bool(self._points) or self.dim_first is not None or self.dim_pending is not None \
            or self.dim_index is not None or bool(self.con_picks) or self._trim_stroke is not None \
            or self.op != _new_op()
        if busy:
            # First Esc: only the shape in progress; the tool stays.
            self.cancel_entity()
            self.message.emit("Drawing cancelled.")
            self.changed.emit()
            return True
        if self.tool != "select":
            # Second Esc: out of the tool, so the next tap selects.
            self.set_tool("select")
            return True
        return False

    # -- the sketch panel's options ----------------------------------------------

    def sketch_name(self):
        """"SketchN", numbered as in the Browser: the features made from a
        sketch in order; a new one is the next."""
        from .browser import sketch_features  # noqa: PLC0415

        made = sketch_features(self._model3d())
        if self.editing is not None and self.editing in made:
            return f"Sketch{made.index(self.editing) + 1}"
        return f"Sketch{len(made) + 1}"

    def set_arc_mode(self, mode):
        if mode in ARC_MODES and mode != self.arc_mode:
            self.cancel_entity()
            self.arc_mode = mode
            self.message.emit(_ARC_HINTS[mode])
            self.changed.emit()

    def set_rect_mode(self, mode):
        self._set_mode("rect_mode", RECT_MODES, _RECT_HINTS, mode)

    def set_line_mode(self, mode):
        self._set_mode("line_mode", LINE_MODES, _LINE_HINTS, mode)

    def set_circle_mode(self, mode):
        self._set_mode("circle_mode", CIRCLE_MODES, _CIRCLE_HINTS, mode)

    def set_xline_mode(self, mode):
        self._set_mode("xline_mode", XLINE_MODES, _XLINE_HINTS, mode)

    def _set_mode(self, attr, modes, hints, mode):
        """A tool's way of drawing (the panel's icon buttons): the shape in
        progress goes, the hint follows."""
        if mode in modes and mode != getattr(self, attr):
            self.cancel_entity()
            setattr(self, attr, mode)
            self.message.emit(hints[mode])
            self.changed.emit()

    def set_construction(self, on):
        self.construction = bool(on)
        self.message.emit("Construction mode: new shapes are guides, never part of a profile."
                          if self.construction else "Normal lines.")
        self.changed.emit()

    def toggle_construction(self):
        """X: with shapes selected, turn them into construction lines (or
        back); otherwise construction mode for the new shapes."""
        if self.state != "sketching":
            return
        picked = self.selected_entities()
        if picked:
            self.set_selected_construction(
                not all(self.sketch.entities[i].get("construction") for i in picked))
        else:
            self.set_construction(not self.construction)

    def set_show_dims(self, on):
        self.show_dims = bool(on)
        self._redraw()
        self.changed.emit()

    def set_show_cons(self, on):
        self.show_cons = bool(on)
        if not self.show_cons and self.selected is not None and self.selected[0] == "con":
            self.selected = None
        self._redraw()
        self.changed.emit()

    def set_constraint_kind(self, kind):
        """The Constraint tool, binding `kind` (the panel's buttons)."""
        if kind not in sk.CONSTRAINT_NAMES:
            return
        self.con_kind = kind
        if self.tool != "constraint":
            self.set_tool("constraint")
        else:
            self.cancel_entity()
            self.selected = None
            self.message.emit(sk.CONSTRAINT_HINTS[kind])
            self.changed.emit()

    def set_show_points(self, on):
        self.show_points = bool(on)
        self._redraw()
        self.changed.emit()

    def set_snap(self, on):
        self.snap_on = bool(on)
        self.changed.emit()

    def look_at(self):
        if self._view is not None and self.state == "sketching" and hasattr(self._view, "look_at_sketch"):
            self._view.look_at_sketch()

    def cancel_entity(self):
        self._box = None
        self._tangent = None
        self._xline_ref = None
        self.op = _new_op()
        self._reset_stroke()
        self._trim_hover = []
        self._points = []
        self._chain_start = None
        self.con_picks = []
        self.dim_first = self.dim_pending = self.dim_index = None
        self._dim_queue, self._dim_auto = [], False
        self.dim_placing = False
        if self._dim_drag == "pending":
            self._dim_drag = None
        self._redraw()

    def undo_last(self):
        if self.sketch is not None:
            self.cancel_entity()
            self.sketch.remove_last()
            self.last_index = len(self.sketch.entities) - 1 if self.sketch.entities else None
            self._redraw()
            self.changed.emit()

    # -- undo / redo while sketching ------------------------------------------

    def _record_history(self):
        """After each change: when the sketch differs from the one last
        recorded, the old one becomes an Undo step (a drag records once,
        on release, as the sketcher signals then)."""
        if self._restoring:
            return
        if self.state != "sketching" or self.sketch is None:
            self._past, self._future = [], []
            self._recorded = self._recorded_sketch = None
            return
        now = copy.deepcopy(self.sketch.to_dict())
        if self._recorded_sketch is not self.sketch:
            # Another sketch (a new one, or a feature's opened to edit):
            # its own history. (The sketcher replaces self.sketch only when
            # one starts or ends, and _step records the one it restores.)
            self._past, self._future = [], []
            self._recorded = None
        if self._recorded is not None and now != self._recorded:
            self._past.append(self._recorded)
            del self._past[:-MAX_SKETCH_UNDO]
            self._future.clear()
        self._recorded = now
        self._recorded_sketch = self.sketch

    def can_undo(self):
        return self.state == "sketching" and bool(self._past)

    def can_redo(self):
        return self.state == "sketching" and bool(self._future)

    def undo(self):
        """The sketch as it was before its last change (Ctrl+Z)."""
        if self.can_undo():
            self._step(self._past, self._future)

    def redo(self):
        """The change Undo took back (Ctrl+Y)."""
        if self.can_redo():
            self._step(self._future, self._past)

    def _step(self, source, target):
        self.cancel_entity()
        target.append(copy.deepcopy(self.sketch.to_dict()))
        saved = source.pop()
        try:
            restored = sk.Sketch(saved["plane"], saved["entities"], saved["dims"], saved["cons"])
        except (ValueError, KeyError, TypeError) as exc:
            # Never expected (it was a valid sketch): keep the current one.
            target.pop()
            self.message.emit(f"Undo failed: {exc}")
            return
        self.sketch = restored
        self.selected = None
        self._drag = None
        self.last_index = len(restored.entities) - 1 if restored.entities else None
        self._recorded = copy.deepcopy(restored.to_dict())
        self._recorded_sketch = restored
        self._restoring = True
        try:
            self._redraw()
            self.changed.emit()
        finally:
            self._restoring = False

    # -- mouse ------------------------------------------------------------------

    def _snapped(self, u, v):
        if not self.snap_on:
            return (float(u), float(v))
        reach = SNAP_PIXELS * (self._view.mm_per_pixel() if self._view else 0.1)
        extra = [self.sketch.origin] + [tuple(p) for p in self._points]
        point, _kind = self.sketch.snap((u, v), self.grid_step, reach, extra)
        return point

    def _on_move(self, u, v):
        if self.state != "sketching":
            return
        if self._dim_drag is not None:
            self._drag_dimension((u, v))
            return
        if self._box is not None:
            self._box_to((u, v))
            return
        self._set_hover(self._hover_at((u, v)))
        if self.tool == "select":
            self._drag_to(u, v)
            return
        if self.tool == "trim":
            self._trim_move((u, v))
            return
        if self.tool in CORNER_TOOLS:
            hover = self._corner_group((u, v))
            if hover != self._corner_hover:
                self._corner_hover = hover
                self._redraw()
            return
        if self.tool == "project":
            curves = self._projectable()
            picked = ops.pick_projected(curves, (u, v), self._reach(), self._project_loops)
            hover = [curves[i] for i in picked] or None
            if hover != self._project_hover:
                self._project_hover = hover
                self._redraw()
            return
        self._mouse = self._snapped(u, v) if self.tool not in ("dimension", "constraint") else None
        if self._mouse is None:
            if self._view is not None:
                self._view.set_cursor_text("")
            return
        if self._view is not None:
            self._view.set_cursor_text(f"{self._mouse[0]:.2f} mm, {self._mouse[1]:.2f} mm")
        self._redraw()

    def _on_press(self, u, v):
        if self.state != "sketching":
            return
        if self._press_dimension((u, v)):
            return
        if self.tool in ("select", "constraint") and self._press_constraint((u, v)):
            return
        if self.tool == "select":
            self._select_at((u, v))
            return
        if self.tool in OP_TOOLS:
            self._op_tap((u, v))
            return
        if self.tool == "trim":
            self._reset_stroke([(float(u), float(v))])
            self._trim_move((u, v))
            return
        if self.tool == "dimension":
            self._dimension_tap((u, v))
            return
        if self.tool == "constraint":
            self._constraint_tap((u, v))
            return
        if self.tool == "project":
            self._project_tap((u, v))
            return
        if self._dim_auto:
            # Drawing on without typing: the size stays as drawn.
            self._drop_auto_dims()
        p = self._snapped(u, v)
        self._points.append(p)
        before = len(self.sketch.entities)
        try:
            self._advance()
        except ValueError as exc:
            self._points.pop()
            self.message.emit(str(exc))
        else:
            self._ask_sizes(before)
        self._redraw()

    def _advance(self):
        pts = self._points
        if self.tool == "line" and self.line_mode == "midpoint":
            if len(pts) == 2:
                m, e = pts
                if math.dist(m, e) < sk.TOLERANCE:
                    raise ValueError("Click an end away from the middle.")
                self._add({"kind": "line", "p1": [2 * m[0] - e[0], 2 * m[1] - e[1]], "p2": list(e)})
                self._points = []
        elif self.tool == "line":
            if len(pts) == 1 and self._chain_start is None:
                self._chain_start = pts[0]
            if len(pts) == 2:
                if math.dist(pts[0], pts[1]) < sk.TOLERANCE:
                    # The same point twice ends the chain.
                    self._points = []
                    self._chain_start = None
                    return
                self._add({"kind": "line", "p1": list(pts[0]), "p2": list(pts[1])})
                closed = self._chain_start is not None and math.dist(pts[1], self._chain_start) < sk.TOLERANCE
                self._points = [] if closed else [pts[1]]
                if closed:
                    self._chain_start = None
        elif self.tool == "rectangle" and self.rect_mode == "corner" and len(pts) == 2:
            self._add({"kind": "rect", "p1": list(pts[0]), "p2": list(pts[1])})
            self._points = []
        elif self.tool == "rectangle" and self.rect_mode == "centre" and len(pts) == 2:
            c, m = pts
            self._add({"kind": "rect", "p1": [2 * c[0] - m[0], 2 * c[1] - m[1]], "p2": list(m)})
            self._points = []
        elif self.tool == "rectangle" and self.rect_mode == "3point" and len(pts) == 3:
            corners = _three_point_rect(*pts)
            if corners is None:
                raise ValueError("Pick the third point off the first side: it sets the height.")
            for i in range(4):
                self._add({"kind": "line", "p1": list(corners[i]), "p2": list(corners[(i + 1) % 4])})
            self._points = []
        elif self.tool == "rectangle" and self.rect_mode == "3point" and len(pts) == 2 \
                and math.dist(pts[0], pts[1]) < sk.TOLERANCE:
            raise ValueError("The first side needs two different points.")
        elif self.tool == "circle" and self.circle_mode == "centre" and len(pts) == 2:
            self._add({"kind": "circle", "c": list(pts[0]), "r": math.dist(pts[0], pts[1])})
            self._points = []
        elif self.tool == "circle" and self.circle_mode == "2point" and len(pts) == 2:
            a, b = pts
            self._add({"kind": "circle", "c": [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], "r": math.dist(a, b) / 2})
            self._points = []
        elif self.tool == "circle" and self.circle_mode == "3point" and len(pts) == 3:
            circle = three_point_circle(*pts)
            if circle is None:
                raise ValueError("Pick three points that are not in a line.")
            self._add(circle)
            self._points = []
        elif self.tool == "xline":
            self._advance_xline()
        elif self.tool == "spline":
            if len(pts) >= 2 and math.dist(pts[-1], pts[-2]) < sk.TOLERANCE:
                pts.pop()                       # the last point twice: done, open
                self._finish_spline()
            elif len(pts) >= 4 and math.dist(pts[-1], pts[0]) < sk.TOLERANCE:
                self._add({"kind": "spline", "pts": [list(p) for p in pts[:-1]], "closed": True})
                self._points = []
            elif len(pts) > sk.MAX_SPLINE_POINTS:
                raise ValueError(f"A spline has at most {sk.MAX_SPLINE_POINTS} points: click the last one "
                                 "again to end it.")
        elif self.tool == "arc" and self.arc_mode == "centre" and len(pts) == 3:
            c, a, b = pts
            self._add({"kind": "arc", "c": list(c), "r": math.dist(c, a),
                       "a0": math.degrees(math.atan2(a[1] - c[1], a[0] - c[0])),
                       "a1": math.degrees(math.atan2(b[1] - c[1], b[0] - c[0]))})
            self._points = []
        elif self.tool == "arc" and self.arc_mode == "3point" and len(pts) == 2 \
                and math.dist(pts[0], pts[1]) < sk.TOLERANCE:
            raise ValueError("The arc's start and end must be different points.")
        elif self.tool == "arc" and self.arc_mode == "3point" and len(pts) == 3:
            arc = three_point_arc(*pts)
            if arc is None:
                raise ValueError("Pick the third point off the line from the start to the end.")
            self._add(arc)
            self._points = []
        elif self.tool == "arc" and self.arc_mode == "tangent" and len(pts) == 1:
            start = self._tangent_start(pts[0])
            if start is None:
                raise ValueError("Tangent arc: start on the end of a line or an arc.")
            self._tangent = start
            self._points = [start[1]]
        elif self.tool == "arc" and self.arc_mode == "tangent" and len(pts) == 2:
            ref, a, direction = self._tangent
            arc = tangent_arc(a, direction, pts[1])
            if arc is None:
                raise ValueError("Pick the end off the line the arc starts along.")
            self._add(arc)
            self._join_tangent(ref, a)
            self._points = []
            self._tangent = None

    # -- dimension new shapes ------------------------------------------------------------

    def set_auto_dims(self, on):
        self.auto_dims = bool(on)
        if not self.auto_dims:
            self._drop_auto_dims()
        self.changed.emit()

    def _ask_sizes(self, before):
        """The shapes the last tap made (entities from `before`): their
        sizes, asked one after another. A 3-point rectangle is four lines:
        its first side's length, then its second's."""
        if not self.auto_dims or self.tool not in ("line", "rectangle", "circle", "arc"):
            return
        new = range(before, len(self.sketch.entities))
        if not new:
            return
        queue = []
        self._dim_centre = None
        if self.tool == "rectangle" and self.rect_mode == "3point":
            queue = [(i, None) for i in list(new)[:2]]
        else:
            for i in new:
                kind = self.sketch.entities[i]["kind"]
                if kind == "rect":
                    queue += [(i, "h"), (i, "v")]
                    if self.rect_mode == "centre":
                        p1, p2 = self.sketch.entities[i]["p1"], self.sketch.entities[i]["p2"]
                        self._dim_centre = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
                elif kind in ("line", "circle", "arc"):
                    queue.append((i, None))
        self._dim_queue = queue
        if self._next_auto_dim():
            self.changed.emit()          # the panel opens the value box

    def _next_auto_dim(self):
        """The next queued size in the value box, measured as the shape is
        now (an earlier size may have moved it); False when none is left."""
        while self._dim_queue:
            index, side = self._dim_queue.pop(0)
            if index >= len(self.sketch.entities):
                continue
            try:
                dim = sk.dimension_for(self.sketch, index, side)
            except (KeyError, ValueError):
                continue
            self.dim_first, self.dim_index, self.dim_pending = None, None, dim
            self.dim_placing = False
            self._dim_auto = True
            # No hint: the value box by the dimension is the prompt (the
            # panel stays short); an older message is cleared.
            self.message.emit("")
            return True
        self._dim_auto = False
        return False

    def _size_about_centre(self, dim, value):
        """A centre rectangle's width or height set about its centre, before
        the dimension holds it (then nothing has to move)."""
        if dim["kind"] not in ("width", "height") or not value > 0:
            return
        index = dim["entity"]
        entity = dict(self.sketch.entities[index])
        p1, p2 = list(entity["p1"]), list(entity["p2"])
        i = 0 if dim["kind"] == "width" else 1
        sign = 1.0 if p2[i] >= p1[i] else -1.0
        p1[i] = self._dim_centre[i] - sign * value / 2
        p2[i] = self._dim_centre[i] + sign * value / 2
        entity["p1"], entity["p2"] = p1, p2
        try:
            self.sketch.replace(index, entity)
        except ValueError:
            pass            # held by a constraint: the dimension moves it its way

    def _drop_auto_dims(self):
        self._dim_queue, self._dim_centre = [], None
        if self._dim_auto:
            self._dim_auto = False
            self.dim_pending = None
            self._redraw()
            self.changed.emit()

    def _chain_follows(self):
        """A line chain goes on from where its last line ends now (its
        length typed may have moved that end)."""
        if self.tool == "line" and len(self._points) == 1 and self.last_index is not None \
                and self.last_index < len(self.sketch.entities):
            last = self.sketch.entities[self.last_index]
            if last["kind"] == "line":
                self._points = [tuple(last["p2"])]

    # -- select tool -----------------------------------------------------------------

    def _select_at(self, point):
        """A tap with Select: a point (then a drag moves it), else a shape's
        outline, else nothing."""
        reach = self._reach()
        ref = self.sketch.nearest_point(point, reach)
        hit = None if ref is not None else self.sketch.nearest_entity(point, reach)
        if ref is not None:
            self.selected, self._drag = ("point", ref), ref
            self.last_index = ref[0]
        elif hit is not None:
            self.selected, self._drag = ("entity", hit[0]), None
            self.last_index = hit[0]
        else:
            # Empty space: the start of a selection box (a tap without a
            # drag clears the selection).
            self.selected = self._drag = None
            self._box = (tuple(point), tuple(point))
        self._redraw()
        self.changed.emit()

    def _box_to(self, point):
        self._box = (self._box[0], tuple(point))
        if self._view is not None:
            self._view.set_cursor_text("")
        self._redraw()

    def _box_is_drag(self):
        (a, b) = self._box
        return math.dist(a, b) >= self._reach() / 3

    def _box_selection(self):
        """The shapes the box being dragged would select."""
        if self._box is None or not self._box_is_drag():
            return []
        return sk.entities_in_box(self.sketch, *self._box)

    def _end_box(self):
        if self.tool in CORNER_TOOLS:
            self._end_corner_box()
            return
        picked = self._box_selection()
        dragged = self._box_is_drag()
        self._box = None
        if len(picked) == 1:
            self.selected, self.last_index = ("entity", picked[0]), picked[0]
        elif picked:
            self.selected = ("entities", picked)
        else:
            self.selected = None
        if dragged:
            self.message.emit(f"{len(picked)} shape{'s' if len(picked) != 1 else ''} selected." if picked
                              else "Nothing in the box (left to right: wholly inside; right to left: touching).")
        self._redraw()
        self.changed.emit()

    def selected_entities(self):
        """The selected shapes' indices: several (a box), one (a shape or
        one of its points), or none."""
        if self.selected is None or self.sketch is None:
            return []
        if self.selected[0] == "entities":
            return [i for i in self.selected[1] if i < len(self.sketch.entities)]
        index = self.selected_index()
        return [] if index is None else [index]

    def set_selected_construction(self, on):
        """The selected shapes as construction lines (guides) or normal."""
        indices = self.selected_entities()
        if not indices or self.sketch is None:
            return
        self.sketch.set_construction(indices, on)
        self.message.emit(f"{len(indices)} shape{'s' if len(indices) != 1 else ''} made "
                          f"{'construction lines' if on else 'normal lines'}.")
        self._redraw()
        self.changed.emit()

    def _drag_to(self, u, v):
        if self._drag is None:
            return
        p = self._snapped(u, v)
        try:
            # The dragged point stays under the pointer as far as the
            # dimensions and constraints let it.
            self.sketch.move_point(self._drag, p)
        except ValueError:
            return  # a degenerate shape, or dimensions that can't hold: stays
        if self._view is not None:
            self._view.set_cursor_text(f"{p[0]:.2f} mm, {p[1]:.2f} mm")
        self._redraw()

    def _on_release(self, _u=None, _v=None):
        if self._trim_stroke is not None:
            self._end_trim()
            return
        if self._box is not None:
            self._end_box()
            return
        if self._dim_drag is not None:
            self._dim_drag = None
            if self.dim_placing:
                # Placed: now its value (the box opens by it).
                self.dim_placing = False
                self.message.emit("")   # the value box by it is the prompt
                self._redraw()
            self.changed.emit()
            return
        if self._drag is not None:
            self._drag = None
            self.changed.emit()   # the panel's values follow the move

    def delete_selected(self):
        if self.sketch is None or self.selected is None:
            return
        if self.selected[0] == "con":
            name = sk.CONSTRAINT_NAMES.get(self.sketch.cons[self.selected[1]]["kind"], "Constraint") \
                if self.selected[1] < len(self.sketch.cons) else "Constraint"
            self.sketch.remove_constraint(self.selected[1])
            self.message.emit(f"{name} deleted (the shapes stay as they are).")
            self.selected = self._drag = None
            self._redraw()
            self.changed.emit()
            return
        if self.selected[0] == "entities":
            indices = self.selected_entities()
            self.sketch.remove_many(indices)
            self.selected = self._drag = None
            self.last_index = None
            self.message.emit(f"{len(indices)} shapes deleted.")
            self._redraw()
            self.changed.emit()
            return
        if self.selected[0] == "dim":
            if self.selected[1] < len(self.sketch.dims):
                self.sketch.remove_dimension(self.selected[1])
                self.message.emit("Dimension deleted (the shape stays as it is).")
            self.selected = self._drag = None
            self.dim_index = None
            self._redraw()
            self.changed.emit()
            return
        index = self.selected[1][0] if self.selected[0] == "point" else self.selected[1]
        self.sketch.remove(index)
        self.selected = self._drag = None
        self.last_index = None
        self.message.emit("Shape deleted.")
        self._redraw()
        self.changed.emit()

    def selected_index(self):
        """The selected shape's index (a shape or one of its points), or None
        (nothing, or a dimension: selected_dimension)."""
        if self.selected is None or self.sketch is None or self.selected[0] in ("dim", "con", "entities"):
            return None
        index = self.selected[1][0] if self.selected[0] == "point" else self.selected[1]
        return index if 0 <= index < len(self.sketch.entities) else None

    def selected_dimension(self):
        """The index of the dimension Select picked, or None."""
        if self.selected is None or self.sketch is None or self.selected[0] != "dim":
            return None
        return self.selected[1] if self.selected[1] < len(self.sketch.dims) else None

    def selected_constraint(self):
        """The index of the constraint whose badge is selected, or None."""
        if self.selected is None or self.sketch is None or self.selected[0] != "con":
            return None
        return self.selected[1] if self.selected[1] < len(self.sketch.cons) else None

    def _reach(self):
        return SNAP_PIXELS * (self._view.mm_per_pixel() if self._view else 0.1)

    # -- trim ---------------------------------------------------------------------

    def _set_cursor(self, tool):
        if self._view is not None and hasattr(self._view, "set_tool_cursor"):
            self._view.set_tool_cursor(tool if self.state == "sketching" else None)

    def _stroke_is_drag(self):
        """A press that moved more than a snap reach is a stroke, else a tap."""
        stroke = self._trim_stroke
        return stroke is not None and len(stroke) > 1 and \
            sum(math.dist(stroke[k], stroke[k + 1]) for k in range(len(stroke) - 1)) > self._reach()

    def _trim_targets(self, point):
        if self._stroke_is_drag():
            # Only the stroke's new segments: a long drag stays smooth.
            stroke = self._trim_stroke
            start = max(self._stroke_done - 1, 0)
            self._stroke_hits += sk.stroke_targets(self.sketch, stroke[start:], self._stroke_seen)
            self._stroke_done = len(stroke)
            return [t for _p, t in self._stroke_hits]
        target = sk.trim_target(self.sketch, point, self._reach())
        return [target] if target is not None else []

    def _reset_stroke(self, stroke=None):
        self._trim_stroke = stroke
        self._stroke_hits, self._stroke_seen, self._stroke_done = [], set(), 0

    def _trim_move(self, point):
        """The pointer with Trim: the stroke grows (a point every few
        pixels), and what would go lights up red."""
        point = (float(point[0]), float(point[1]))
        stroke = self._trim_stroke
        if stroke is not None and math.dist(stroke[-1], point) > 0.25 * self._reach():
            stroke.append(point)
        self._trim_hover = [sk.trim_polyline(t) for t in self._trim_targets(point)]
        self._redraw()

    def _end_trim(self):
        """The button let go: trim what the stroke crossed, or the piece
        tapped. Each piece is found again after the one before goes."""
        if self._stroke_is_drag():
            self._trim_targets(self._trim_stroke[-1])     # its last segment too
            points = [p for p, _t in self._stroke_hits]
            reach = sk._JOIN
        else:
            points, reach = [self._trim_stroke[0]], self._reach()
        self._reset_stroke()
        count = 0
        for p in points:
            target = sk.trim_target(self.sketch, p, reach)
            if target is None:
                continue
            try:
                sk.trim(self.sketch, target)
            except ValueError as exc:
                self.message.emit(str(exc))
                break
            count += 1
        else:
            self.message.emit(f"{count} piece{'s' if count != 1 else ''} trimmed." if count
                              else "Nothing to trim there.")
        if count:
            self.selected = self._drag = None
            self.last_index = None
        self._trim_hover = []
        self._redraw()
        self.changed.emit()

    def _fill_rings(self):
        """sketch.fill_rings, found again only when the shapes change (a
        pointer move redraws, and overlapping shapes take a while)."""
        key = repr(self.sketch.entities)
        if self._fills[0] != key:
            self._fills = (key, sk.fill_rings(self.sketch))
        return self._fills[1]

    def _open_end_rings(self):
        """Rings round the ends that touch nothing (sketch.open_ends),
        found again only when the shapes change."""
        key = repr(self.sketch.entities)
        if self._open_ends[0] != key:
            self._open_ends = (key, sk.open_ends(self.sketch))
        r = _OPEN_END_PIXELS * (self._view.mm_per_pixel() if self._view else 0.1)
        return [[(u + r * math.cos(math.pi * k / 8), v + r * math.sin(math.pi * k / 8)) for k in range(17)]
                for u, v in self._open_ends[1]]

    # -- geometric constraints ------------------------------------------------------

    def _badge(self):
        return _BADGE_PIXELS * (self._view.mm_per_pixel() if self._view else 0.1)

    def _constraint_under(self, point):
        if not self.show_cons or self.sketch is None:
            return None
        return sk.constraint_at(self.sketch, point, self._badge())

    def _press_constraint(self, point):
        """A press on a constraint's badge selects it. True when it was on
        one."""
        index = self._constraint_under(point)
        if index is None:
            return False
        self.con_picks = []
        self.selected, self._drag = ("con", index), None
        name = sk.CONSTRAINT_NAMES.get(self.sketch.cons[index]["kind"], "Constraint")
        self.message.emit(f"{name} selected: Backspace (or Delete in the panel) removes it.")
        self._redraw()
        self.changed.emit()
        return True

    def _constraint_tap(self, point):
        """A tap with the Constraint tool: one more pick for the kind; the
        constraint is added once there are enough."""
        self.selected = None
        pick = sk.constraint_pick(self.sketch, self.con_kind, point, self._reach())
        if pick is None:
            if self.con_picks:
                self.con_picks = []
                self.message.emit("Picks cleared. " + sk.CONSTRAINT_HINTS[self.con_kind])
            self._redraw()
            self.changed.emit()
            return
        picks = self.con_picks + [pick]
        try:
            con, hint = sk.build_constraint(self.sketch, self.con_kind, picks)
        except ValueError as exc:
            self.message.emit(str(exc))
            self._redraw()
            return
        if con is None:
            self.con_picks = picks
            self.message.emit(hint)
        else:
            self.con_picks = []
            try:
                self.sketch.add_constraint(con)
                self.message.emit(f"{sk.CONSTRAINT_NAMES[self.con_kind]} added. "
                                  + sk.CONSTRAINT_HINTS[self.con_kind])
            except ValueError as exc:
                self.message.emit(str(exc))
        self._redraw()
        self.changed.emit()

    # -- dimensions in the view: drag, double tap ----------------------------------

    def _dimension_under(self, point):
        """The dimension under a press: "pending" (the new one, waiting for
        its value), an index, or None. Select and Dimension take its text
        or its line; the drawing tools only its text, so drawing near a
        dimension line still draws."""
        text_only = self.tool not in ("select", "dimension")
        reach, gap = self._reach(), self._gap()
        if self.dim_pending is not None and sk.dimension_hit(
                self.sketch, self.dim_pending, point, gap, reach, text_only) is not None:
            return "pending"
        if not self.show_dims:
            return None
        return sk.dimension_at(self.sketch, point, gap, reach, text_only)

    def _press_dimension(self, point):
        """A press on a dimension: it can be dragged; Select and Dimension
        select it. True when the press was on one."""
        target = self._dimension_under(point)
        if target is None:
            return False
        self._dim_drag, self._dim_press, self._dim_moved = target, point, False
        if target != "pending" and self.tool in ("select", "dimension"):
            if self.dim_index is not None or self.dim_pending is not None:
                self.dim_first = self.dim_pending = self.dim_index = None   # another one: drop the box
            self.selected, self._drag = ("dim", target), None
            self.message.emit("Dimension selected: drag it to move it, double tap it to change its value, "
                              "Backspace deletes it.")
        self._redraw()
        self.changed.emit()
        return True

    def _drag_dimension(self, point):
        """The dragged dimension passes through the pointer (its line's
        distance from the shape, or a leader's direction). A small wobble
        of a tap doesn't move it."""
        if not self._dim_moved and math.dist(point, self._dim_press) < self._reach() / 3:
            return
        self._dim_moved = True
        gap = self._gap()
        if self._dim_drag == "pending":
            if self.dim_pending is not None:
                self.dim_pending = sk.placed_dimension(self.sketch, self.dim_pending, point, gap)
        elif self._dim_drag < len(self.sketch.dims):
            placed = sk.placed_dimension(self.sketch, self.sketch.dims[self._dim_drag], point, gap)
            try:
                self.sketch.place_dimension(self._dim_drag, placed)
            except ValueError:
                return
        self._redraw()
        if self._view is not None:
            self._view.set_cursor_text("")

    def _on_double(self, u, v):
        """A double tap on a dimension: its value, in the box by it."""
        if self.state != "sketching":
            return
        self._dim_drag = None
        target = self._dimension_under((u, v))
        if target is not None and target != "pending":
            self._edit_dimension(target)
            self._redraw()
            self.changed.emit()

    def edit_dimension(self, index):
        """Open dimension `index`'s value (the panel's Change Value)."""
        if self.sketch is not None and 0 <= index < len(self.sketch.dims):
            self._edit_dimension(index)
            self._redraw()
            self.changed.emit()

    def _edit_dimension(self, index):
        self.dim_first, self.dim_pending, self.dim_index = None, None, index
        self.message.emit("")   # the value box by it is the prompt

    def dimension_text_world(self):
        """Where the text of the dimension being typed is, in the world (for
        the value box next to it), or None."""
        on_card = self.dimension_being_set()
        if on_card is None or self.sketch is None:
            return None
        _lines, text = sk.dimension_graphics(self.sketch, on_card[0], self._gap())
        return sk.to_world(self.sketch.plane, text, 0.03)

    def sketch_centre_world(self):
        """The middle of the sketch's points, in the world (the value box
        opens away from it), or None."""
        if self.sketch is None:
            return None
        keys = self.sketch.key_points()
        if not keys:
            return None
        middle = (sum(k[0] for k in keys) / len(keys), sum(k[1] for k in keys) / len(keys))
        return sk.to_world(self.sketch.plane, middle, 0.03)

    def _dimension_tap(self, point):
        """What a tap does with the Dimension tool (a press on a dimension
        is _press_dimension's): a point starts (or ends) a distance; a
        shape's outline asks for its size."""
        reach = self._reach()
        ref = self.sketch.nearest_point(point, reach)
        hit = None if ref is not None else self.sketch.nearest_entity(point, reach)
        if ref is not None and self.dim_first is None:
            self.dim_first, self.dim_pending, self.dim_index = ref, None, None
            self.message.emit("Tap a second point for the distance between them.")
        elif ref is not None and ref != self.dim_first:
            self.dim_pending = sk.distance_between(self.sketch, self.dim_first, ref)
            self.dim_first, self.dim_index = None, None
            self._start_placing(point)
        elif hit is not None:
            # On the side tapped from the start: it used to show below (or
            # right of) the shape first and jump to the side once dragged.
            self.dim_pending = sk.dimension_at_tap(self.sketch, sk.dimension_for(self.sketch, *hit), point,
                                                   self._gap())
            self.dim_first = self.dim_index = None
            self._start_placing(point)
        else:
            self.dim_first = self.dim_pending = self.dim_index = None
            self.selected = None
        self._redraw()
        self.changed.emit()

    def _start_placing(self, point):
        """The new dimension follows the pointer until the button is let go
        (a tap without a drag leaves it where it would be by default)."""
        self.selected = None
        self._dim_drag, self._dim_press, self._dim_moved = "pending", point, False
        self.dim_placing = True
        self.message.emit("Drag the dimension where you want it, then let go.")

    def dimension_for_box(self):
        """The dimension the value box is for, or None: (dim, existing);
        none while a new one is still being placed."""
        return None if self.dim_placing else self.dimension_being_set()

    def delete_key(self):
        """Backspace / Delete in the 3D view: the dimension whose value is
        open, else the selected dimension or shape."""
        if self.state != "sketching":
            return
        if self.dim_index is not None:
            self.delete_dimension()
        elif self.selected is not None:
            self.delete_selected()

    # -- hover -------------------------------------------------------------------

    def _hover_at(self, point):
        """What a press there would take: a dimension, a constraint's badge,
        else (Select, Dimension and Constraint) a point, else a shape's
        outline (Constraint: what its kind would pick)."""
        target = self._dimension_under(point)
        if target is not None:
            return ("dim", target)
        if self.tool in ("select", "constraint"):
            con = self._constraint_under(point)
            if con is not None:
                return ("con", con)
        if self.tool == "constraint":
            pick = sk.constraint_pick(self.sketch, self.con_kind, point, self._reach())
            if pick is None:
                return None
            if pick[0] == "origin":
                return ("origin", None)
            return ("point", pick[1]) if pick[0] == "point" else ("curve", pick[1])
        if self.tool not in ("select", "dimension"):
            return None
        reach = self._reach()
        ref = self.sketch.nearest_point(point, reach)
        if ref is not None:
            return ("point", ref)
        hit = self.sketch.nearest_entity(point, reach)
        return ("entity", hit[0]) if hit is not None else None

    def _set_hover(self, hover):
        if hover != self.hover:
            self.hover = hover
            self._redraw()

    def apply_dimension(self, value, axis=None):
        """OK on the dimension card: add the pending dimension, or change
        the picked one; ValueError (nothing changes) when it can't hold."""
        if self.sketch is None:
            return
        if self.dim_index is not None:
            self.sketch.set_dimension(self.dim_index, value, axis)
        elif self.dim_pending is not None:
            if self._dim_auto and self._dim_centre is not None:
                self._size_about_centre(self.dim_pending, value)
            dim = dict(self.dim_pending, value=value)
            if axis is not None and dim["kind"] == "distance":
                dim["axis"] = axis
            self.sketch.add_dimension(sk.fixed_placement(self.sketch, dim, self._gap()))
        else:
            return
        self.dim_first = self.dim_pending = self.dim_index = None
        if self._dim_auto:
            self._chain_follows()
            if not self._next_auto_dim():
                self.message.emit("Sizes set: draw the next shape.")
        else:
            self.message.emit("Dimension set. Tap another shape, two points, or a dimension.")
        self._redraw()
        self.changed.emit()

    def delete_dimension(self):
        if self.sketch is not None and self.dim_index is not None:
            self.sketch.remove_dimension(self.dim_index)
            self.dim_index = None
            self.selected = None
            self.message.emit("Dimension deleted (the shape stays as it is).")
            self._redraw()
            self.changed.emit()

    def cancel_dimension(self):
        if self._dim_auto:
            self.message.emit("Size kept as drawn.")
        self._dim_queue, self._dim_auto = [], False
        self.dim_first = self.dim_pending = self.dim_index = None
        self._redraw()
        self.changed.emit()

    def dimension_being_set(self):
        """The dimension on the card: (dim dict, is an existing one), or None."""
        if self.sketch is None:
            return None
        if self.dim_index is not None and self.dim_index < len(self.sketch.dims):
            return self.sketch.dims[self.dim_index], True
        if self.dim_pending is not None:
            return self.dim_pending, False
        return None

    def _dashes(self, points):
        """A construction line's dashes, DASH_PIXELS long with GAP_PIXELS
        between them at the view's zoom."""
        mm = self._view.mm_per_pixel() if self._view is not None else 0.1
        return dashed(points, DASH_PIXELS * mm, GAP_PIXELS * mm)

    def _gap(self):
        return 6 * (self._view.mm_per_pixel() if self._view else 0.1)

    # -- Modify and Pattern ------------------------------------------------------------

    def _op_tap(self, point):
        s, reach = self.sketch, self._reach()
        if self.tool in CORNER_TOOLS:
            group = self._corner_group(point)
            if group:
                self._take_corners(group)
            else:
                # Empty space: a box (left to right the corners inside it,
                # right to left also the shapes it touches), as in Select.
                self._corner_hover = []
                self._box = (tuple(point), tuple(point))
            return
        pick = self.op["pick"]
        if pick == "line":
            ref = s.nearest_curve(point, reach)
            if ref is None or not sk.cs.is_straight(s.entities, ref):
                self.message.emit("Tap a straight line (or a rectangle's side) to mirror about.")
                return
            self.op["line"] = ref
        elif pick == "centre":
            self.op["centre"] = self._snapped(*point)
        else:
            hit = s.nearest_entity(point, reach)
            if hit is None:
                return
            objects = self.op["objects"]
            if hit[0] in objects:
                objects.remove(hit[0])
            else:
                objects.append(hit[0])
        self._redraw()
        self.changed.emit()

    # -- Fillet / Chamfer corners ---------------------------------------------------------

    def _corner_group(self, point):
        if self.sketch is None:
            return []
        return ops.corner_group(self.sketch, point, self._reach(), self.corner_mode)

    def _take_corners(self, points):
        """A tap: add these corners, or drop them (Remove, or all picked)."""
        if not points:
            return
        picked = self.op["corners"]

        def has(p):
            return any(math.dist(p, q) <= sk.TOLERANCE for q in picked)

        if self.corner_removing or all(has(p) for p in points):
            self.op["corners"] = [q for q in picked if not any(math.dist(p, q) <= sk.TOLERANCE for p in points)]
        else:
            new = [tuple(p) for p in points if not has(p)]
            room = ops.MAX_CORNERS - len(picked)
            if len(new) > room:
                self.message.emit(f"At most {ops.MAX_CORNERS} corners at a time: OK these, then add more.")
                new = new[:max(0, room)]
            self.op["corners"] = picked + new
        self._redraw()
        self.changed.emit()

    def _box_corners(self):
        """The corners the box being dragged would take."""
        if self._box is None or not self._box_is_drag() or self.sketch is None:
            return []
        return ops.corners_in_box(self.sketch, *self._box)

    def _end_corner_box(self):
        """A box's corners are added (a tap on a picked corner drops it)."""
        points = self._box_corners()
        dragged = self._box_is_drag()
        self._box = None
        picked = self.op["corners"]
        new = [tuple(p) for p in points if not any(math.dist(p, q) <= sk.TOLERANCE for q in picked)]
        room = ops.MAX_CORNERS - len(picked)
        if len(new) > room:
            self.message.emit(f"At most {ops.MAX_CORNERS} corners at a time: OK these, then add more.")
            new = new[:max(0, room)]
        self.op["corners"] = picked + new
        if dragged and not points:
            self.message.emit("No corner in the box (left to right: inside it; right to left: "
                              "the shapes it touches).")
        self._redraw()
        self.changed.emit()

    def set_corner_mode(self, mode):
        if mode not in dict(CORNER_MODES):
            raise ValueError(f"unknown corner mode {mode!r}")
        self.corner_mode = mode
        self._corner_hover = []
        if self.tool in CORNER_TOOLS:
            name = "Fillet" if self.tool == "sketch_fillet" else "Chamfer"
            self.message.emit(f"{name}: {_CORNER_HINTS[mode]}.")
        self._redraw()
        self.changed.emit()

    def set_corner_removing(self, removing):
        self.corner_removing = bool(removing)
        self.changed.emit()

    def remove_corner(self, index):
        """The list's remove button: drop one picked corner."""
        if 0 <= index < len(self.op["corners"]):
            del self.op["corners"][index]
            self._redraw()
            self.changed.emit()

    def _corner_result(self):
        """The sketch with the picked corners rounded (a copy); ValueError
        with what is wrong."""
        kind = "fillet" if self.tool == "sketch_fillet" else "chamfer"
        size = self.op_values["radius" if kind == "fillet" else "chamfer"]
        return ops.round_corners(self.sketch, self.op["corners"], size, kind)

    def _apply_corners(self):
        try:
            result = self._corner_result()
        except ValueError as exc:
            self.message.emit(str(exc))
            return
        n = len(self.op["corners"])
        # The same Sketch object, changed in place: the sketch's history
        # (and anything holding it) follows it.
        self.sketch.entities, self.sketch.dims, self.sketch.cons = result.entities, result.dims, result.cons
        self.last_index = None
        done = "rounded" if self.tool == "sketch_fillet" else "cut"
        self.message.emit(f"{n} corner{'s' if n != 1 else ''} {done}.")
        self.op = _new_op()
        self._corner_hover = []
        self._redraw()
        self.changed.emit()

    def set_op_pick(self, pick):
        """What the next tap picks: the shapes, the mirror line or the centre."""
        if pick in ("objects", "line", "centre"):
            self.op["pick"] = pick
            self.changed.emit()

    def set_op_value(self, key, value):
        """A value typed in the panel: the preview follows (the panel isn't
        rebuilt, so typing goes on)."""
        if key not in self.op_values:
            raise KeyError(key)
        self.op_values[key] = bool(value) if key == "flip" else \
            int(value) if key in ("count", "nx", "ny") else float(value)
        self._redraw()

    def clear_op(self):
        self.op = _new_op()
        self._redraw()
        self.changed.emit()

    def op_result(self):
        """The shapes the tool would add now; ValueError with what is missing."""
        o, v, s = self.op, self.op_values, self.sketch
        objects = [i for i in o["objects"] if 0 <= i < len(s.entities)]
        if self.tool == "mirror":
            if o["line"] is None:
                raise ValueError("Pick the mirror line.")
            a, b = sk.curve_segment(s.entities[o["line"][0]], o["line"][1])
            return ops.mirrored(s.entities, [i for i in objects if i != o["line"][0]], a, b)
        if self.tool == "circular":
            if o["centre"] is None:
                raise ValueError("Pick the centre point.")
            return ops.circular(s.entities, objects, o["centre"], v["count"], v["angle"])
        if self.tool == "rectangular":
            return ops.rectangular(s.entities, objects, v["nx"], v["dx"], v["ny"], v["dy"])
        if self.tool == "offset":
            return ops.offset(s.entities, objects, -v["distance"] if v["flip"] else v["distance"])
        return []

    def apply_op(self):
        """OK: add the result (the picked shapes stay as they are); Fillet
        / Chamfer round the picked corners."""
        if self.tool in CORNER_TOOLS:
            self._apply_corners()
            return
        try:
            new = self.op_result()
            if len(self.sketch.entities) + len(new) > sk.MAX_ENTITIES:
                raise ValueError(f"A sketch has at most {sk.MAX_ENTITIES} entities.")
        except ValueError as exc:
            self.message.emit(str(exc))
            return
        for entity in new:
            self.last_index = self.sketch.add(entity)
        self.message.emit(f"{len(new)} shape{'s' if len(new) != 1 else ''} added.")
        self.op = _new_op()
        self._redraw()
        self.changed.emit()

    def _op_drawing(self, world):
        """The picked shapes (selected), the mirror line (hover), the centre
        (a selected point) and the result (orange, as a rubber band)."""
        if self.tool in CORNER_TOOLS:
            # The picked corners as selected points, and the shapes the
            # rounding changes or adds as the preview.
            points = world(self.op["corners"])
            try:
                before = self.sketch.entities
                preview = [world(_polyline(e)) for e in self._corner_result().entities if e not in before]
            except ValueError:
                preview = []
            return [], [], points, preview
        if self.tool not in OP_TOOLS:
            return [], [], [], []
        entities = self.sketch.entities
        selected = [world(_polyline(entities[i])) for i in self.op["objects"] if i < len(entities)]
        hover = []
        if self.op["line"] is not None and self.op["line"][0] < len(entities):
            hover.append(world(sk.curve_polyline(entities[self.op["line"][0]], self.op["line"][1])))
        points = world([self.op["centre"]]) if self.op["centre"] is not None else []
        try:
            preview = [world(_polyline(e)) for e in self.op_result()]
        except (ValueError, KeyError, IndexError):
            preview = []
        return selected, hover, points, preview

    # -- X-Line --------------------------------------------------------------------

    def _xline(self, p, d):
        """A construction line through p along unit d, long enough to cross
        the whole part either way (a sketch holds lines, not infinite ones)."""
        size = getattr(self._plugin, "part_size", None)
        half = min(max(2.0 * (size() if size is not None else 100.0), 100.0), 4e4)
        return {"kind": "line", "p1": [p[0] - d[0] * half, p[1] - d[1] * half],
                "p2": [p[0] + d[0] * half, p[1] + d[1] * half], "construction": True}

    def _xline_direction(self, through):
        """The X-Line's direction now (two points: towards `through`)."""
        mode = self.xline_mode
        if mode == "horizontal":
            return (1.0, 0.0)
        if mode == "vertical":
            return (0.0, 1.0)
        if mode in ("parallel", "perpendicular"):
            if self._xline_ref is None:
                return None
            d = self._xline_ref[1]
            return d if mode == "parallel" else (-d[1], d[0])
        a = self._points[0]
        length = math.dist(a, through)
        if length < sk.TOLERANCE:
            return None
        return ((through[0] - a[0]) / length, (through[1] - a[1]) / length)

    def _xline_preview(self, m):
        if self.xline_mode in ("parallel", "perpendicular") and self._xline_ref is None:
            return None
        d = self._xline_direction(m)
        if d is None:
            return None
        through = self._points[0] if self.xline_mode == "2point" else m
        return self._xline(through, d)

    def _advance_xline(self):
        pts = self._points
        mode = self.xline_mode
        if mode in ("horizontal", "vertical"):
            self._add(self._xline(pts[0], self._xline_direction(pts[0])))
            self._points = []
        elif mode in ("parallel", "perpendicular") and self._xline_ref is None:
            ref = self.sketch.nearest_curve(pts[0], self._reach())
            if ref is None or not sk.cs.is_straight(self.sketch.entities, ref):
                raise ValueError(f"{mode.title()} X-Line: tap a straight line first.")
            a, b = sk.curve_segment(self.sketch.entities[ref[0]], ref[1])
            length = math.dist(a, b)
            self._xline_ref = (ref, ((b[0] - a[0]) / length, (b[1] - a[1]) / length))
            self.message.emit("Now click a point the X-Line passes through.")
        elif mode in ("parallel", "perpendicular"):
            ref = self._xline_ref[0]
            self._add(self._xline(pts[-1], self._xline_direction(pts[-1])))
            try:
                self.sketch.add_constraint({"kind": mode, "a": list(ref), "b": [self.last_index, "edge"]})
            except ValueError:
                pass   # already level or plumb (and so constrained), or the most a sketch holds
            self._points = []
            self._xline_ref = None
        elif len(pts) == 2:
            d = self._xline_direction(pts[1])
            if d is None:
                raise ValueError("Click a second point away from the first.")
            self._add(self._xline(pts[0], d))
            self._points = []

    def _tangent_start(self, point):
        """The end of a line or arc a tangent arc starts on (within the snap
        reach): ([entity, name], the end, the direction it leaves in, away
        from that shape), or None."""
        reach = self._reach()
        best, best_d = None, reach
        for i, e in enumerate(self.sketch.entities):
            if e["kind"] not in ("line", "arc"):
                continue
            for name in ("p1", "p2"):
                p = sk.cs.point(self.sketch.entities, [i, name])
                d = math.dist(point, p)
                # Of ends that meet (a corner), the first shape's.
                if d < best_d or (best is None and d <= reach):
                    best, best_d = ([i, name], p, _leaving(e, name)), d
        return best

    def _join_tangent(self, ref, point):
        """The new arc (the last shape) joined to the end it started on and
        tangent to that shape; already true, so nothing moves."""
        arc = self.last_index
        for con in ({"kind": "coincident", "a": [arc, "p1" if _same_point(self.sketch, arc, "p1", point) else "p2"],
                     "b": list(ref)},
                    {"kind": "tangent", "a": [ref[0], "edge"], "b": [arc, "edge"]}):
            try:
                self.sketch.add_constraint(con)
            except ValueError:
                pass   # e.g. the most constraints a sketch holds

    # -- project ------------------------------------------------------------------

    def _projectable(self):
        """The curves Project can take, on this sketch's plane: the part's
        edges, and the shapes of the other sketches (not this one's)."""
        if self._project_curves is None:
            world = []
            if self._view is not None and hasattr(self._view, "model_edges"):
                world += self._view.model_edges()
            for index, feature in enumerate(self._model3d()):
                if index != self.editing and feature.get("sketch"):
                    world += sketch_outlines(feature)
            self._project_curves = ops.project_curves(self.sketch.plane, world)
            # Closed loops (a rectangle, a face's outline): a tap inside one
            # takes it whole.
            self._project_loops = ops.projected_loops(self._project_curves)
        return self._project_curves

    def _project_tap(self, point):
        curves = self._projectable()
        picked = ops.pick_projected(curves, point, self._reach(), self._project_loops)
        if not picked:
            self.message.emit(_PROJECT_HINT)
            return
        before = len(self.sketch.entities)
        try:
            for index in picked:
                self.last_index = ops.project(self.sketch, curves[index])
        except ValueError as exc:
            self.message.emit(str(exc))
        added = self.sketch.entities[before:]
        if added:
            kinds = sorted({"rectangle" if e["kind"] == "rect" else e["kind"] for e in added})
            self.message.emit(f"Projected: {len(added)} shape{'s' if len(added) != 1 else ''} "
                              f"({', '.join(kinds)}), fixed where they are. Delete a Fix constraint to move one.")
        self._project_hover = None
        self._redraw()
        self.changed.emit()

    def _finish_spline(self):
        """The spline being drawn, added open (2 points or more), when the
        tool changes, the sketch is finished, or the last point is clicked
        twice."""
        if self.tool == "spline" and len(self._points) >= 2 and self.sketch is not None:
            try:
                self._add({"kind": "spline", "pts": [list(p) for p in self._points]})
            except ValueError as exc:
                self.message.emit(str(exc))
        if self.tool == "spline":
            self._points = []

    def _add(self, entity):
        if self.construction:
            entity = dict(entity, construction=True)
        self.last_index = self.sketch.add(entity)
        # Drawn from the origin (snapped there): held on it, as in a CAD
        # program, so a size typed next grows the shape about the origin.
        if len(self.sketch.cons) < sk.cs.MAX_CONSTRAINTS:
            self.sketch.cons += sk.origin_constraints(self.sketch.entities, self.last_index, self.sketch.origin)
        self.changed.emit()

    def set_last_value(self, key, value):
        """A typed value for the last entity (panel); ValueError if refused."""
        if self.sketch is None or self.last_index is None:
            return
        entity = dict(self.sketch.entities[self.last_index])
        if key in ("u1", "v1", "u2", "v2"):
            point = "p1" if key.endswith("1") else "p2"
            p = list(entity[point])
            p[0 if key.startswith("u") else 1] = value
            entity[point] = p
        elif key in ("cu", "cv"):
            c = list(entity["c"])
            c[0 if key == "cu" else 1] = value
            entity["c"] = c
        elif key == "d":
            entity["r"] = value / 2
        elif key in ("r", "a0", "a1"):
            entity[key] = value
        elif key in ("w", "h"):
            p1, p2 = list(entity["p1"]), list(entity["p2"])
            i = 0 if key == "w" else 1
            p2[i] = p1[i] + (value if p2[i] >= p1[i] else -value)
            entity["p2"] = p2
        self.sketch.replace(self.last_index, entity)
        self._redraw()
        self.changed.emit()

    def last_entity(self):
        if self.sketch is None or self.last_index is None or self.last_index >= len(self.sketch.entities):
            return None
        return self.sketch.entities[self.last_index]

    # -- drawing ------------------------------------------------------------------

    def redraw(self):
        """Draw the sketch again (the view's dimension look changed)."""
        self._redraw()

    def _redraw(self):
        if self._view is None or self.sketch is None or self.state != "sketching":
            return
        plane = self.sketch.plane

        def world(points):
            return [sk.to_world(plane, p, 0.03) for p in points]

        lines = [world(_polyline(e)) for e in self.sketch.entities if not e.get("construction")]
        construction = [world(dash) for e in self.sketch.entities if e.get("construction")
                        for dash in self._dashes(_polyline(e))]
        # The shapes' points (ends, corners, centres), when shown.
        points = world(_entity_points(self.sketch.entities)) if self.show_points else []
        preview = []
        if self._points and self._mouse is not None:
            # In construction mode the rubber band is dashed too.
            preview = [world(line) for e in self._rubber_band()
                       for line in (self._dashes(_polyline(e)) if self.construction else [_polyline(e)])]
        # The selection (Select's shape or point, the Dimension tool's first
        # point): CAD_SKETCH_SELECTED_COLOR, thicker, over the sketch.
        chosen = self.selected_index()
        selected, selected_points = [], []
        if chosen is not None and self.selected[0] == "entity":
            selected.append(world(_polyline(self.sketch.entities[chosen])))
        if self.selected is not None and self.selected[0] == "entities":
            selected += [world(_polyline(self.sketch.entities[i])) for i in self.selected_entities()]
        if chosen is not None and self.selected[0] == "point":
            selected_points += world([sk.cs.point(self.sketch.entities, self.selected[1])])
        if self.dim_first is not None:
            selected_points += world([sk.cs.point(self.sketch.entities, self.dim_first)])
        # The Constraint tool's picks so far, and a selected constraint's
        # shapes and points.
        for pick in self.con_picks:
            drawn_pick = world(sk.pick_polyline(self.sketch, pick))
            if pick[0] in ("point", "origin"):
                selected_points += drawn_pick
            else:
                selected.append(drawn_pick)
        picked_con = self.selected_constraint()
        if picked_con is not None:
            selected += [world(line) for line in sk.constraint_shapes(self.sketch, picked_con)]
            selected_points += world(sk.constraint_points(self.sketch, picked_con))
        # What is under the pointer (not what is already selected).
        hover, hover_points = [], []
        h = self.hover if self.hover != self.selected else None
        if h is not None and h[0] == "entity" and h[1] < len(self.sketch.entities):
            hover.append(world(_polyline(self.sketch.entities[h[1]])))
        elif h is not None and h[0] == "point" and h[1][0] < len(self.sketch.entities):
            hover_points += world([sk.cs.point(self.sketch.entities, h[1])])
        elif h is not None and h[0] == "origin":
            hover_points += world([self.sketch.origin])
        elif h is not None and h[0] == "curve" and h[1][0] < len(self.sketch.entities):
            hover.append(world(sk.curve_polyline(self.sketch.entities[h[1][0]], h[1][1])))
        elif h is not None and h[0] == "con" and h[1] < len(self.sketch.cons):
            hover += [world(line) for line in sk.constraint_shapes(self.sketch, h[1])]
            hover_points += world(sk.constraint_points(self.sketch, h[1]))
        hover_con = h[1] if h is not None and h[0] == "con" else None
        if self.tool in CORNER_TOOLS:
            # The corners a tap would take there.
            hover_points += world(self._corner_hover)
        # A selection box: what it would take lights up as the hover.
        box = None
        if self._box is not None and self._box_is_drag():
            if self.tool in CORNER_TOOLS:
                hover_points += world(self._box_corners())
            else:
                hover += [world(_polyline(self.sketch.entities[i])) for i in self._box_selection()]
            (a, b) = self._box
            corners = [a, (b[0], a[1]), b, (a[0], b[1]), a]
            crossing = b[0] < a[0]
            outline = [world(d) for d in self._dashes(corners)] if crossing else [world(corners)]
            box = (outline, world(corners[:4]), crossing)
        hover_dim = h[1] if h is not None and h[0] == "dim" else None
        size = 6 * self._view.mm_per_pixel()
        marks = [self._mouse] if self._mouse is not None and self.tool != "select" else []
        snap = []
        for u, v in marks:
            snap += [world([(u - size, v), (u + size, v)]), world([(u, v - size), (u, v + size)])]
        # The closed profiles, filled (what Extrude will use).
        fills = [(world(ring), hole) for ring, hole in self._fill_rings()]
        # Dimensions: lines, text and arrowheads; the one being typed orange,
        # the selected one in the selection colour.
        gap = self._gap()
        on_card = self.dimension_being_set()
        picked_dim = self.selected_dimension()

        def drawn(dim, state):
            dim_lines, text = sk.dimension_graphics(self.sketch, dim, gap)
            arrows = [world(arrow) for arrow in sk.dimension_arrows(self.sketch, dim, gap)]
            return ([world(line) for line in dim_lines], sk.to_world(plane, text, 0.03),
                    sk.dimension_text(dim), state, arrows)

        dims = []
        for i, dim in enumerate(self.sketch.dims if self.show_dims else ()):
            state = "edit" if on_card is not None and on_card[1] and i == self.dim_index else \
                "selected" if i == picked_dim else "hover" if i == hover_dim else ""
            dims.append(drawn(dim, state))
        if on_card is not None and not on_card[1]:
            dims.append(drawn(on_card[0], "edit"))
        # Constraint badges: plain, selected or under the pointer.
        badges = []
        if self.show_cons:
            for index, kind, centre in sk.constraint_marks(self.sketch, self._badge()):
                state = "selected" if index == picked_con else "hover" if index == hover_con else ""
                badges.append(([world(line) for line in sk.constraint_glyph(kind, centre, self._badge())], state))
        op_selected, op_hover, op_points, op_preview = self._op_drawing(world)
        selected += op_selected
        hover += op_hover
        selected_points += op_points
        preview += op_preview
        trim = [world(line) for line in self._trim_hover] if self.tool == "trim" else []
        if self.tool == "project" and self._project_hover:
            hover += [world(line) for line in self._project_hover]
        stroke = [world(self._trim_stroke)] if self._trim_stroke and len(self._trim_stroke) > 1 else []
        rings = [world(ring) for ring in self._open_end_rings()]
        self._view.set_sketch_drawing(lines, preview, snap, fills, dims, construction, points,
                                      selected, selected_points, hover, hover_points, badges, box,
                                      trim=trim, stroke=stroke, open_ends=rings,
                                      origin=world([self.sketch.origin]))

    def _rubber_band(self):
        pts, m = self._points, self._mouse
        try:
            if self.tool == "line" and self.line_mode == "midpoint":
                c = pts[0]
                return [{"kind": "line", "p1": (2 * c[0] - m[0], 2 * c[1] - m[1]), "p2": m}]
            if self.tool == "line":
                return [{"kind": "line", "p1": pts[0], "p2": m}]
            if self.tool == "xline":
                line = self._xline_preview(m)
                return [line] if line is not None else []
            if self.tool == "spline":
                pts = [tuple(p) for p in pts] + [tuple(m)]
                if len(pts) == 2 or math.dist(pts[-1], pts[-2]) < sk.TOLERANCE:
                    return [{"kind": "line", "p1": pts[0], "p2": pts[-1]}] if math.dist(pts[0], pts[-1]) > 0 \
                        else []
                return [{"kind": "spline", "pts": pts}]
            if self.tool == "rectangle" and self.rect_mode == "centre":
                c = pts[0]
                return [{"kind": "rect", "p1": (2 * c[0] - m[0], 2 * c[1] - m[1]), "p2": m}]
            if self.tool == "rectangle" and self.rect_mode == "3point":
                if len(pts) == 1:
                    return [{"kind": "line", "p1": pts[0], "p2": m}]
                corners = _three_point_rect(pts[0], pts[1], m)
                if corners is None:
                    return [{"kind": "line", "p1": pts[0], "p2": pts[1]}]
                return [{"kind": "line", "p1": corners[i], "p2": corners[(i + 1) % 4]} for i in range(4)]
            if self.tool == "rectangle":
                return [{"kind": "rect", "p1": pts[0], "p2": m}]
            if self.tool == "circle" and self.circle_mode == "2point":
                return [{"kind": "circle", "c": ((pts[0][0] + m[0]) / 2, (pts[0][1] + m[1]) / 2),
                         "r": max(math.dist(pts[0], m) / 2, 1e-3)}]
            if self.tool == "circle" and self.circle_mode == "3point":
                if len(pts) == 1:
                    return [{"kind": "line", "p1": pts[0], "p2": m}]
                circle = three_point_circle(pts[0], pts[1], m)
                return [circle] if circle is not None else [{"kind": "line", "p1": pts[0], "p2": pts[1]}]
            if self.tool == "circle":
                return [{"kind": "circle", "c": pts[0], "r": max(math.dist(pts[0], m), 1e-3)}]
            if self.tool == "arc" and self.arc_mode == "3point":
                if len(pts) == 1:
                    return [{"kind": "line", "p1": pts[0], "p2": m}]
                arc = three_point_arc(pts[0], pts[1], m)
                return [arc] if arc is not None else [{"kind": "line", "p1": pts[0], "p2": pts[1]}]
            if self.tool == "arc" and self.arc_mode == "tangent":
                if self._tangent is None:
                    return []
                arc = tangent_arc(self._tangent[1], self._tangent[2], m)
                return [arc] if arc is not None else [{"kind": "line", "p1": pts[0], "p2": m}]
            if self.tool == "arc":
                c = pts[0]
                if len(pts) == 1:
                    return [{"kind": "line", "p1": c, "p2": m}]
                a = pts[1]
                return [{"kind": "arc", "c": c, "r": math.dist(c, a),
                         "a0": math.degrees(math.atan2(a[1] - c[1], a[0] - c[0])),
                         "a1": math.degrees(math.atan2(m[1] - c[1], m[0] - c[0]))}]
        except (ValueError, ZeroDivisionError):
            pass
        return []

    # -- extrude -----------------------------------------------------------------------

    def extrude(self, distance, mode, through=False, flip=False, **options):
        """Add the finished sketch's extrude to the design (one Undo step).
        `options`: sketch.extrude_feature's direction, extent, distance2,
        to, name, body."""
        if self.finished is None:
            raise ValueError("Draw a sketch first: New Sketch, then Finish Sketch.")
        feature = sk.extrude_feature(self.finished, distance, mode, through, flip, **options)
        model3d = list((self._plugin.context.design.current() or {}).get("model3d", []))
        self._plugin.context.design.set_model3d(with_new(self._plugin, model3d, feature))
        self.finished = None
        self._show_finished()
        self.message.emit(f"Added: {sk.describe(feature)}.")
        self.changed.emit()

    def delete_feature(self, index):
        model3d = list((self._plugin.context.design.current() or {}).get("model3d", []))
        if 0 <= index < len(model3d):
            removed = model3d.pop(index)
            self._plugin.context.design.set_model3d(model3d)
            self.message.emit(f"Deleted: {sk.describe(removed)} (Undo on the 2D page brings it back).")
            self.changed.emit()


def _polyline(e):
    """An entity as points to draw."""
    kind = e["kind"]
    if kind == "line":
        return [tuple(e["p1"]), tuple(e["p2"])]
    if kind == "rect":
        (u0, v0), (u1, v1) = e["p1"], e["p2"]
        return [(u0, v0), (u1, v0), (u1, v1), (u0, v1), (u0, v0)]
    if kind == "circle":
        return [sk._polar(e["c"], e["r"], 360.0 * i / 72) for i in range(73)]
    if kind == "arc":
        sweep = sk._sweep(e)
        n = max(4, int(sweep / 5))
        return [sk._polar(e["c"], e["r"], e["a0"] + sweep * i / n) for i in range(n + 1)]
    if kind == "spline":
        return sk.spline_polyline(e)
    return []


def dashed(points, dash, gap):
    """A polyline cut into dashes `dash` long, `gap` apart (a list of
    polylines; a curve's dashes follow it). Too many dashes (a huge line
    zoomed in) and it stays whole."""
    if dash <= 0 or gap <= 0 or len(points) < 2:
        return [list(points)]
    total = sum(math.dist(points[k], points[k + 1]) for k in range(len(points) - 1))
    if total / (dash + gap) > 2000:
        return [list(points)]
    out, current = [], [tuple(points[0])]
    drawing, left = True, dash
    for k in range(len(points) - 1):
        a, b = points[k], points[k + 1]
        length = math.dist(a, b)
        pos = 0.0
        while length - pos > left:
            pos += left
            t = pos / length
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            if drawing:
                current.append(p)
                out.append(current)
            else:
                current = [p]
            drawing = not drawing
            left = dash if drawing else gap
        left -= length - pos
        if drawing:
            current.append(tuple(b))
    if drawing and len(current) > 1:
        out.append(current)
    return out


def sketch_outlines(feature):
    """A feature's sketch as world polylines (the Browser's eye), or []."""
    try:
        sketch = sk.Sketch(feature["plane"], feature.get("sketch", []))
    except (KeyError, TypeError, ValueError):
        return []
    return [[sk.to_world(sketch.plane, p, 0.03) for p in _polyline(e)] for e in sketch.entities]


def _circumcentre(a, b, m):
    d = 2 * (a[0] * (b[1] - m[1]) + b[0] * (m[1] - a[1]) + m[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    sa, sb, sm = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, m[0] ** 2 + m[1] ** 2
    return ((sa * (b[1] - m[1]) + sb * (m[1] - a[1]) + sm * (a[1] - b[1])) / d,
            (sa * (m[0] - b[0]) + sb * (a[0] - m[0]) + sm * (b[0] - a[0])) / d)


def three_point_circle(a, b, m):
    """The circle through three points, or None when they are in a line."""
    c = _circumcentre(a, b, m)
    if c is None:
        return None
    r = math.dist(c, a)
    return {"kind": "circle", "c": [c[0], c[1]], "r": r} if 0.005 <= r <= 1e5 else None


def three_point_arc(a, b, m):
    """The arc from a to b through m (the circle through the three, swept
    the way that passes m), or None when they are in a line."""
    c = _circumcentre(a, b, m)
    if c is None or math.dist(a, b) < sk.TOLERANCE:
        return None
    r = math.dist(c, a)
    if not 0.005 <= r <= 1e5:
        return None

    def angle(p):
        return math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))

    a0, a1, am = angle(a), angle(b), angle(m)
    # Counterclockwise from a0 to a1 passes m, or else the arc runs b -> a.
    if (am - a0) % 360.0 > (a1 - a0) % 360.0:
        a0, a1 = a1, a0
    return {"kind": "arc", "c": [c[0], c[1]], "r": r, "a0": a0, "a1": a1}


def tangent_arc(a, direction, b):
    """The arc that leaves a along `direction` (a unit vector) and ends at
    b, or None when b is straight ahead (or behind)."""
    n = (-direction[1], direction[0])            # left of the direction
    w = (b[0] - a[0], b[1] - a[1])
    side = n[0] * w[0] + n[1] * w[1]
    if abs(side) < 1e-9 or math.hypot(*w) < sk.TOLERANCE:
        return None
    s = (w[0] ** 2 + w[1] ** 2) / (2 * side)      # signed: the centre is left (+) or right (-)
    c = (a[0] + n[0] * s, a[1] + n[1] * s)
    r = abs(s)
    if not 0.005 <= r <= 1e5:
        return None
    ang_a = math.degrees(math.atan2(a[1] - c[1], a[0] - c[0]))
    ang_b = math.degrees(math.atan2(b[1] - c[1], b[0] - c[0]))
    # A centre on the left turns counterclockwise from a; on the right,
    # clockwise, kept as the counterclockwise arc from b to a.
    a0, a1 = (ang_a, ang_b) if s > 0 else (ang_b, ang_a)
    return {"kind": "arc", "c": [c[0], c[1]], "r": r, "a0": a0, "a1": a1}


def _leaving(entity, name):
    """The direction a shape's end `name` points away from the shape: a
    line straight on, an arc along its curve."""
    if entity["kind"] == "line":
        p, q = (entity["p1"], entity["p2"]) if name == "p2" else (entity["p2"], entity["p1"])
        length = math.dist(p, q)
        return ((q[0] - p[0]) / length, (q[1] - p[1]) / length)
    angle = math.radians(entity["a1"] if name == "p2" else entity["a0"])
    ccw = (-math.sin(angle), math.cos(angle))     # the way the arc runs (a0 -> a1)
    return ccw if name == "p2" else (-ccw[0], -ccw[1])


def _same_point(sketch, index, name, point):
    return math.dist(sk.cs.point(sketch.entities, [index, name]), point) <= 10 * sk.TOLERANCE


def _three_point_rect(a, b, c):
    """The corners of the rectangle with side a-b and its far side through
    c's distance from it (on c's side), or None when c is on the line."""
    ab = (b[0] - a[0], b[1] - a[1])
    length = math.hypot(*ab)
    if length < sk.TOLERANCE:
        return None
    n = (-ab[1] / length, ab[0] / length)
    h = (c[0] - a[0]) * n[0] + (c[1] - a[1]) * n[1]
    if abs(h) < sk.TOLERANCE:
        return None
    return [tuple(a), tuple(b), (b[0] + n[0] * h, b[1] + n[1] * h), (a[0] + n[0] * h, a[1] + n[1] * h)]


def _entity_points(entities):
    """Each shape's own points, for the Points display: ends, corners and
    centres."""
    out = []
    for e in entities:
        kind = e["kind"]
        if kind == "line":
            out += [tuple(e["p1"]), tuple(e["p2"])]
        elif kind == "rect":
            (u0, v0), (u1, v1) = e["p1"], e["p2"]
            out += [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        elif kind in ("circle", "arc"):
            out.append(tuple(e["c"]))
            if kind == "arc":
                out += list(sk.arc_ends(e))
        elif kind == "spline":
            out += [tuple(p) for p in e["pts"]]
    return out

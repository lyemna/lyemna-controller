# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The part as a graph of nodes (experimental, no Qt): parametric design.

Nodes make values and shapes and pass them along wires, as the HAL
editor's nodes pass signals (the same canvas draws them,
cnc_ui/widgets/node_canvas.py). For example:

    Plane XY -> Sketch -> Rectangle -> Circle -> Extrude -> Part
    (Sketch.sketch -> Rectangle.sketch, Rectangle.result -> Circle.sketch...)
    Number 80 -> Rectangle.width          Number 10 -> Extrude.distance

Change the 80 and the part follows. A sketch is passed along a chain:
each shape node takes the sketch, adds its shape and passes it on, so a
circle inside a rectangle is a hole in it, as in the 3D sketch.

Port types (what a wire carries): number, plane, sketch, body; an
input's value (option, or text: a list of numbers) is set on the pin,
not wired. An unwired number
input has its own value (as a HAL setp); a plane, sketch or body input
that is required must be wired (problems()).

The model is only the nodes, their pin values and the links; where the
cards are drawn is the canvas layout. Every change goes through the
methods here, which check it (NodeError, a ValueError): a value of the
right type and range, wires of the same type, an input fed by one wire,
no loop. from_dict checks a saved graph the same way.

compile_model3d() turns the graph into the CAD kernel's 3D features
(model3d, as the 3D tools make them): the nodes in dependency order,
each Extrude one feature named after its node, so the worker, STEP
export, Undo / Redo and the .lyd file stay as they are.

Fillet and Chamfer, on a sketch's corners or a body's edges, pick what
they round by a rule, not by a point picked on the screen: a point moves
away as soon as a value upstream changes, a rule ("the sides of the
extrude", "corners 1, 3") is worked out again at every build. The 3D
view's Numbers button shows the corners' and edges' numbers.
"""

import math
import re
from dataclasses import dataclass

from cnc_ui import node_graph as ng

from . import sketch as sk
from . import sketch_ops as so

PORT_TYPES = ("number", "plane", "sketch", "body", "option", "text", "corners", "edges", "points")
SET_TYPES = ("number", "option", "text")                 # set on the pin, not wired
# What a wire may carry: corners / edges are a Corner / Edge Selection's
# choice, wired into Fillet / Chamfer nodes (one selection, several nodes);
# points are a Construction node's points, where a Rectangle / Circle clones.
WIRED_TYPES = ("number", "plane", "sketch", "body", "corners", "edges", "points")
MAX_NODES = 300
MAX_LABEL = 40                  # a node's name (its card title, its feature's name)
# The nodes with an eye on their card, and its default: an Extrude's body
# shown in the part (off: suppressed, as the Browser's eye), a sketch's
# drawing shown in the 3D view (on: drawn there, as the Browser's sketch eye).
EYE_DEFAULTS = {"extrude": True, "fillet": True, "chamfer": True, "sketch": False, "rectangle": False,
                "circle": False, "merge_sketches": False, "sketch_fillet": False, "sketch_chamfer": False, "construction": False,
                "combine_bodies": True}
MAX_LINKS = 1000
MAX_VALUE = 100000.0       # mm or a plain number
_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_PICKS = 100                 # corners / edges one Fillet / Chamfer node takes by number
MAX_PICK_NUMBER = 10000
MAX_POINTS = 200                # the points one Construction node gives (clones of one shape)
_NUMBERS = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$")


class NodeError(ValueError):
    """A change or a saved graph that doesn't fit, with the reason."""


@dataclass(frozen=True)
class Port:
    name: str
    type: str
    default: object = None
    low: float = -MAX_VALUE        # a number's range
    high: float = MAX_VALUE
    options: tuple = ()            # an option's choices
    required: bool = True          # a plane / sketch / body input must be wired
    multi: bool = False            # an input that takes any number of wires (a list)


@dataclass(frozen=True)
class NodeType:
    title: str
    category: str
    description: str
    inputs: tuple = ()
    outputs: tuple = ()


def _num(name, default, low=-MAX_VALUE, high=MAX_VALUE):
    return Port(name, "number", float(default), float(low), float(high))


_SIZE = 0.01                    # mm: the smallest size of a shape
_PLANE_OUT = (Port("plane", "plane"),)
_SKETCH_IN = Port("sketch", "sketch")
# A shape node passes the sketch on with its shape added: "result".
_SKETCH_OUT = (Port("result", "sketch"),)
_NUMBERS_IN = Port("numbers", "text", "")
# Wired: the shape is drawn once at every point (x, y then move each copy).
_POINTS_IN = Port("points", "points", required=False)
_POINTS_HELP = (" With points wired in (a Construction node's), one copy is drawn at every point, moved by x, y.")
_POINT_RULES = ("corners", "centres", "all")
_CORNER_RULES = ("all", "last", "numbers")
_EDGE_RULES = ("side", "start", "end", "feature", "all", "numbers")
_CORNERS_HELP = ("corners: all; last (the shape wired in just before, e.g. the Rectangle); numbers (typed in "
                 "numbers, as 1, 3 or 2-4: the 3D view's 123 button shows them).")
_EDGES_HELP = ("edges: side (along the extrude wired in: a plate's or a pocket's corners); start (on its sketch "
               "plane: a boss's foot, a pocket's rim); end (its far face: a boss's top, a pocket's floor); feature "
               "(every edge the extrude made); all (the whole body); numbers (typed in, as 1, 3 or 2-4: the 3D "
               "view's 123 button shows them).")


def _corner_node(title, size_name, size, verb):
    return NodeType(
        title, "Sketch",
        f"{verb} corners of the sketch. {_CORNERS_HELP} A Corner Selection wired into selection wins.",
        (_SKETCH_IN, _num(size_name, size, _SIZE, 10000.0),
         Port("corners", "option", "all", options=_CORNER_RULES), _NUMBERS_IN,
         Port("selection", "corners", required=False)), _SKETCH_OUT)


def _edge_node(title, size_name, size, verb):
    return NodeType(
        title, "Features",
        f"{verb} edges of the body. {_EDGES_HELP} An Edge Selection wired into selection wins. "
        "A sketch wired into shapes keeps only the edges over its shapes (the plate's outline, not its "
        "holes, say).",
        (Port("body", "body"), _num(size_name, size, _SIZE, 1000.0),
         Port("edges", "option", "side", options=_EDGE_RULES), _NUMBERS_IN,
         Port("selection", "edges", required=False), Port("shapes", "sketch", required=False)),
        (Port("result", "body"),))

# Node types: their inputs (left of the card) and outputs (right).
CATALOG = {
    "number": NodeType("Number", "Values", "A number to wire into sizes and distances.",
                       (_num("value", 10.0),), (Port("out", "number"),)),
    "add": NodeType("Add", "Math", "a + b", (_num("a", 0.0), _num("b", 0.0)), (Port("result", "number"),)),
    "subtract": NodeType("Subtract", "Math", "a − b", (_num("a", 0.0), _num("b", 0.0)),
                         (Port("result", "number"),)),
    "multiply": NodeType("Multiply", "Math", "a × b", (_num("a", 1.0), _num("b", 1.0)),
                         (Port("result", "number"),)),
    "divide": NodeType("Divide", "Math", "a ÷ b (b not 0)", (_num("a", 1.0), _num("b", 1.0)),
                       (Port("result", "number"),)),
    "plane_xy": NodeType("Plane XY", "Planes", "The XY plane at the origin (seen from the top).", (), _PLANE_OUT),
    "plane_xz": NodeType("Plane XZ", "Planes", "The XZ plane at the origin (seen from the front).", (), _PLANE_OUT),
    "plane_yz": NodeType("Plane YZ", "Planes", "The YZ plane at the origin (seen from the side).", (), _PLANE_OUT),
    "offset_plane": NodeType("Offset Plane", "Planes", "A plane moved along its normal.",
                             (Port("plane", "plane"), _num("distance", 10.0)), (Port("result", "plane"),)),
    "sketch": NodeType("Sketch", "Sketch", "An empty sketch on a plane; wire it through shapes.",
                       (Port("plane", "plane"),), (Port("sketch", "sketch"),)),
    "rectangle": NodeType("Rectangle", "Sketch",
                          "Adds a rectangle (centred on x, y) to the sketch. fillet rounds its corners to that "
                          "radius, chamfer bevels them by that distance (0: square; one of the two): all four, "
                          "or with a Corner Selection wired into selection only the corners it numbers (1 to 4 "
                          "counter-clockwise from the bottom left; with points wired in, 5 to 8 the second "
                          "copy's, and so on)." + _POINTS_HELP,
                          (_SKETCH_IN, _num("width", 40.0, _SIZE), _num("height", 20.0, _SIZE), _num("x", 0.0),
                           _num("y", 0.0), _num("fillet", 0.0, 0.0, 10000.0), _num("chamfer", 0.0, 0.0, 10000.0),
                           Port("selection", "corners", required=False), _POINTS_IN), _SKETCH_OUT),
    "circle": NodeType("Circle", "Sketch",
                       "Adds a circle (centred on x, y) to the sketch. A ring other than 0 adds a second circle "
                       "round the same centre: above 0 outside it, that much bigger all round; below 0 inside "
                       "it, that much smaller (less than the radius). The two make a ring (extruded, a tube or "
                       "a washer)." + _POINTS_HELP,
                       (_SKETCH_IN, _num("diameter", 20.0, _SIZE), _num("x", 0.0), _num("y", 0.0),
                        _num("ring", 0.0, -10000.0, 10000.0), _POINTS_IN),
                       _SKETCH_OUT),
    # The sketch's shapes as guides (dashed, never extruded or rounded),
    # their points where a Rectangle / Circle clones.
    "construction": NodeType(
        "Construction", "Sketch",
        "Turns the shape wired in into construction (a dotted guide, never extruded). shapes: last (the "
        "shape wired in just before, e.g. the Rectangle) or all. keep: convert (the shapes become guides) "
        "or copy (they stay shapes, a guide copy is added, as a projection). offset: a guide that far from "
        "them (negative: inside a closed shape, e.g. -10 for holes 10 mm in from a plate's edge). points: "
        "the guide's points at corners (rectangles' corners, line and arc ends), centres (circles', arcs' and rectangles' "
        "centres) or all; wire them into a Rectangle's or Circle's points to clone it there.",
        (_SKETCH_IN, Port("shapes", "option", "last", options=("last", "all")),
         Port("keep", "option", "convert", options=("convert", "copy")), _num("offset", 0.0, -10000.0, 10000.0),
         Port("at", "option", "corners", options=_POINT_RULES)),
        (Port("result", "sketch"), Port("points", "points"))),
    # Branches of one sketch brought back together (a Construction's
    # circles and a Sketch Fillet's rounded outline, say): one sketch.
    "merge_sketches": NodeType(
        "Merge Sketches", "Sketch",
        "One sketch with the shapes of every sketch wired into its sketch pin (one wire passes it on "
        "as it is, while you wire the next), "
        "on the first one's plane: all must be on the same plane. A shape found in two of them (the "
        "same rectangle down both branches) is kept once.",
        (Port("sketch", "sketch", multi=True),), _SKETCH_OUT),
    "sketch_fillet": _corner_node("Sketch Fillet", "radius", 2.0, "Rounds"),
    "sketch_chamfer": _corner_node("Sketch Chamfer", "distance", 1.0, "Bevels"),
    "extrude": NodeType("Extrude", "Features",
                        "Extrudes the sketch's closed shapes: a new body, or with a target body wired, joined "
                        "to it, cut from it or kept where they meet.",
                        (_SKETCH_IN, _num("distance", 10.0, _SIZE, 5000.0), Port("target", "body", required=False),
                         Port("operation", "option", "join", options=("join", "cut", "intersect"))),
                        (Port("body", "body"),)),
    "fillet": _edge_node("Fillet", "radius", 2.0, "Rounds"),
    "chamfer": _edge_node("Chamfer", "distance", 1.0, "Bevels"),
    "corner_selection": NodeType(
        "Corner Selection", "Selection",
        f"Which corners: wire it into Sketch Fillet / Sketch Chamfer nodes (one choice for several), or "
        f"into a Rectangle's selection (its own corners, 1 to 4). "
        f"{_CORNERS_HELP}",
        (Port("corners", "option", "all", options=_CORNER_RULES), _NUMBERS_IN), (Port("selection", "corners"),)),
    "edge_selection": NodeType(
        "Edge Selection", "Selection",
        f"Which edges: wire it into Fillet / Chamfer nodes (one choice for several). {_EDGES_HELP}",
        (Port("edges", "option", "side", options=_EDGE_RULES), _NUMBERS_IN), (Port("selection", "edges"),)),
    # Bodies made one (as Merge Sketches does sketches): a body of its own
    # name, for the features after it.
    "combine_bodies": NodeType(
        "Combine Bodies", "Features",
        "One body from every body wired into its body pin (one wire passes it on, named after this "
        "node): they are joined where they touch, kept together as one body where they don't.",
        (Port("body", "body", multi=True),), (Port("result", "body"),)),
    "part": NodeType("Part", "Output",
                     "The finished part: one body, named after this node, from every body wired in (several "
                     "are combined into it).",
                     (Port("body", "body", multi=True),), ()),
}
CATEGORIES = ("Values", "Math", "Planes", "Sketch", "Selection", "Features", "Output")


def options_of(node_type, short):
    """The choices of input `short` of `node_type` (an option), or ()."""
    port = _port(node_type, short) if node_type in CATALOG else None
    return port.options if port is not None and port.type == "option" else ()


def _port(node_type, short, outputs=False):
    for port in (CATALOG[node_type].outputs if outputs else CATALOG[node_type].inputs):
        if port.name == short:
            return port
    return None


def parse_numbers(text):
    """The numbers a "numbers" text asks for ("1, 3, 5-7"), sorted, each
    once; NodeError for anything else. Empty: []."""
    if not isinstance(text, str) or len(text) > 400:
        raise NodeError("numbers: type them as 1, 3 or 2-4.")
    out = set()
    for part in text.replace(";", ",").split(","):
        if not part.strip():
            continue
        found = _NUMBERS.match(part)
        if found is None:
            raise NodeError(f"numbers: {part.strip()!r} is not a number or a range (2-4).")
        low = int(found.group(1))
        high = int(found.group(2) or low)
        if not 1 <= low <= high <= MAX_PICK_NUMBER:
            raise NodeError(f"numbers: {part.strip()} is not a range from 1 up.")
        if high - low + 1 + len(out) > MAX_PICKS:
            raise NodeError(f"numbers: at most {MAX_PICKS}.")
        out.update(range(low, high + 1))
    return sorted(out)


def format_numbers(numbers):
    """[1, 2, 3, 5] as "1-3, 5"."""
    runs, out = [], []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    for low, high in runs:
        out.append(str(low) if low == high else f"{low}-{high}")
    return ", ".join(out)


def check_value(port, value):
    """`value` for input `port`, as stored: a finite number in its range,
    one of an option's choices, or a numbers text (tidied: "1-3, 5");
    NodeError otherwise."""
    if port.type == "number":
        if isinstance(value, str):
            try:
                value = float(value.strip().replace(",", "."))
            except ValueError:
                raise NodeError(f"{port.name}: type a number.") from None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise NodeError(f"{port.name}: type a number.")
        if not port.low <= value <= port.high:
            raise NodeError(f"{port.name} must be {port.low:g} to {port.high:g}.")
        return float(value)
    if port.type == "option":
        if value not in port.options:
            raise NodeError(f"{port.name}: one of {', '.join(port.options)}.")
        return value
    if port.type == "text":
        return format_numbers(parse_numbers(value))
    raise NodeError(f"{port.name} takes a wire, not a value.")


def format_value(value):
    return f"{value:g}" if isinstance(value, float) else str(value)


class DesignNodes:
    """The nodes ({id: type}), their input values ({id: {pin: value}}) and
    the links ({input pin: output pin}, pins as "id.short"). An input that
    takes several wires (Port.multi) keeps them in `multi` ({input pin:
    [output pins]}, in the order wired), never in `links`, so code that
    follows one wire into an input still reads `links`."""

    def __init__(self):
        self.types = {}
        self.values = {}
        self.links = {}
        self.multi = {}
        self.labels = {}                # {id: name the user gave} (else its id)
        self.eyes = {}                  # {id: bool} where it differs from EYE_DEFAULTS

    # -- nodes --------------------------------------------------------------------

    def add_node(self, node_type, node_id=None):
        """A new node of `node_type` with its default values; its id."""
        if node_type not in CATALOG:
            raise NodeError(f"No node type {node_type!r}.")
        if len(self.types) >= MAX_NODES:
            raise NodeError(f"At most {MAX_NODES} nodes.")
        if node_id is None:
            n = 1
            while f"{node_type}{n}" in self.types:
                n += 1
            node_id = f"{node_type}{n}"
        if not isinstance(node_id, str) or not _ID.match(node_id) or node_id in self.types:
            raise NodeError(f"Bad or taken node id {node_id!r}.")
        self.types[node_id] = node_type
        self.values[node_id] = {p.name: p.default for p in CATALOG[node_type].inputs
                                if p.type in SET_TYPES}
        return node_id

    def remove_node(self, node_id):
        if node_id not in self.types:
            raise NodeError(f"No node {node_id!r}.")
        self.links = {i: o for i, o in self.links.items() if _node(i) != node_id and _node(o) != node_id}
        multi = {i: [o for o in outs if _node(o) != node_id] for i, outs in self.multi.items()
                 if _node(i) != node_id}
        self.multi = {i: outs for i, outs in multi.items() if outs}
        del self.types[node_id], self.values[node_id]
        self.labels.pop(node_id, None)
        self.eyes.pop(node_id, None)

    def label(self, node_id):
        """The node's name: the one the user gave, else its id."""
        return self.labels.get(node_id) or node_id

    def set_label(self, node_id, text):
        """Name the node (its card title, its feature in the Browser); empty
        text gives it back its id. NodeError for a bad name."""
        if node_id not in self.types:
            raise NodeError(f"No node {node_id!r}.")
        if text is None:
            text = ""
        if not isinstance(text, str):
            raise NodeError("A node's name is text.")
        text = text.strip()
        if len(text) > MAX_LABEL or any(ord(c) < 32 or ord(c) == 127 for c in text):
            raise NodeError(f"A node's name is up to {MAX_LABEL} plain characters.")
        if text and text != node_id:
            self.labels[node_id] = text
        else:
            self.labels.pop(node_id, None)

    def eye(self, node_id):
        """The node's eye (True: shown), or None for a node without one."""
        default = EYE_DEFAULTS.get(self.types.get(node_id))
        return None if default is None else self.eyes.get(node_id, default)

    def set_eye(self, node_id, shown):
        default = EYE_DEFAULTS.get(self.types.get(node_id))
        if default is None:
            raise NodeError(f"{node_id} has no eye.")
        if bool(shown) == default:
            self.eyes.pop(node_id, None)
        else:
            self.eyes[node_id] = bool(shown)

    # -- pins and wires -------------------------------------------------------------

    def port(self, pin):
        """(port, is an output) of pin "id.short"; NodeError when none."""
        node_id, _dot, short = str(pin).partition(".")
        node_type = self.types.get(node_id)
        if node_type is not None:
            for outputs in (False, True):
                port = _port(node_type, short, outputs)
                if port is not None:
                    return port, outputs
        raise NodeError(f"No pin {pin!r}.")

    def wires(self):
        """Every wire as (input pin, output pin): one per single input, each
        of a multi input's."""
        out = list(self.links.items())
        for inp, outs in self.multi.items():
            out += [(inp, o) for o in outs]
        return out

    def wired(self, pin):
        """True when at least one wire goes into input `pin`."""
        return pin in self.links or bool(self.multi.get(pin))

    def connect(self, a, b):
        """Wire output to input (either order): same type, one wire into an
        input (a new one replaces it) unless the input is a multi one (the
        wire is added; the same output twice is refused), no loop. Returns
        (output, input)."""
        (pa, a_out), (pb, b_out) = self.port(a), self.port(b)
        if a_out == b_out:
            raise NodeError("Wire an output to an input.")
        out, inp, port_out, port_in = (a, b, pa, pb) if a_out else (b, a, pb, pa)
        if port_in.type not in WIRED_TYPES:
            raise NodeError(f"{port_in.name} is set on the node, not wired.")
        if port_out.type != port_in.type:
            raise NodeError(f"A {port_out.type} can't go into a {port_in.type} input.")
        if _node(out) == _node(inp) or _node(out) in self.downstream(_node(inp)):
            raise NodeError("That wire would make a loop.")
        count = len(self.links) + sum(len(o) for o in self.multi.values())
        if port_in.multi:
            if out in self.multi.get(inp, ()):
                raise NodeError(f"{out} is already wired into {inp}.")
            if count >= MAX_LINKS:
                raise NodeError(f"At most {MAX_LINKS} wires.")
            self.multi.setdefault(inp, []).append(out)
            return out, inp
        if inp not in self.links and count >= MAX_LINKS:
            raise NodeError(f"At most {MAX_LINKS} wires.")
        self.links[inp] = out
        return out, inp

    def disconnect(self, pin):
        """Remove the wires into input `pin`, or every wire out of output `pin`."""
        _port_, is_out = self.port(pin)
        if is_out:
            self.links = {i: o for i, o in self.links.items() if o != pin}
            multi = {i: [o for o in outs if o != pin] for i, outs in self.multi.items()}
            self.multi = {i: outs for i, outs in multi.items() if outs}
        else:
            self.links.pop(pin, None)
            self.multi.pop(pin, None)

    def disconnect_wire(self, out, inp):
        """Remove the one wire from output `out` into input `inp`."""
        self.port(out), self.port(inp)
        if self.links.get(inp) == out:
            del self.links[inp]
        elif out in self.multi.get(inp, ()):
            self.multi[inp].remove(out)
            if not self.multi[inp]:
                del self.multi[inp]
        else:
            raise NodeError(f"No wire from {out} into {inp}.")

    def set_value(self, pin, value):
        port, is_out = self.port(pin)
        if is_out:
            raise NodeError("An output's value comes from its node.")
        self.values[_node(pin)][port.name] = check_value(port, value)

    def downstream(self, node_id):
        """The nodes fed, directly or not, by `node_id`."""
        feeds = {}
        for inp, out in self.wires():
            feeds.setdefault(_node(out), set()).add(_node(inp))
        seen, todo = set(), [node_id]
        while todo:
            for nxt in feeds.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen

    def order(self):
        """The node ids, each after the nodes that feed it (steady order:
        by name among those ready)."""
        needs = {n: set() for n in self.types}
        for inp, out in self.wires():
            needs[_node(inp)].add(_node(out))
        done, out = set(), []
        while len(out) < len(needs):
            ready = sorted((n for n in needs if n not in done and needs[n] <= done), key=ng.natural_key)
            if not ready:                   # never: connect refuses loops
                raise NodeError("The graph has a loop.")
            out += ready
            done.update(ready)
        return out

    def problems(self):
        """[(level, text, pin)]: required inputs with no wire."""
        out = []
        for node_id in sorted(self.types, key=ng.natural_key):
            for port in CATALOG[self.types[node_id]].inputs:
                pin = f"{node_id}.{port.name}"
                if port.type in ("plane", "sketch", "body") and port.required and not self.wired(pin):
                    out.append(("error", f"{node_id}: wire a {port.type} into {port.name}.", pin))
        return out

    # -- for the canvas ---------------------------------------------------------------

    def graph(self):
        """The graph the node canvas draws (node_graph.Graph): a card per
        node, a signal per output that has wires (named after the output)."""
        g = ng.Graph()
        for node_id, node_type in self.types.items():
            node = ng.Node(name=node_id, comp=node_type, label=self.labels.get(node_id))
            spec = CATALOG[node_type]
            for port, direction in [(p, "in") for p in spec.inputs] + [(p, "out") for p in spec.outputs]:
                full = f"{node_id}.{port.name}"
                value = self.values[node_id].get(port.name) if direction == "in" else None
                pin = ng.Pin(name=full, node=node_id, short=port.name, type=port.type, dir=direction, sure=True,
                             value=None if value is None else format_value(value),
                             multi=direction == "in" and port.multi)
                node.pins[port.name] = pin
                g.pins[full] = pin
            g.nodes[node_id] = node
        for inp, out in self.wires():
            sig = g.signals.setdefault(out, ng.Signal(name=out, type=self.port(out)[0].type, pins=[out]))
            sig.pins.append(inp)
            g.pins[out].signal = g.pins[inp].signal = out
        g.problems = [ng.Problem(level, text, "pin", pin) for level, text, pin in self.problems()]
        return g

    # -- saving -------------------------------------------------------------------------

    def to_dict(self):
        nodes = []
        for n, t in self.types.items():
            item = {"id": n, "type": t, "values": dict(self.values[n])}
            if n in self.labels:
                item["label"] = self.labels[n]
            if n in self.eyes:
                item["eye"] = self.eyes[n]
            nodes.append(item)
        return {"nodes": nodes, "links": [{"from": o, "to": i} for i, o in self.wires()]}

    @classmethod
    def from_dict(cls, data):
        """A saved graph, checked as if built by hand; NodeError with the
        reason for anything odd."""
        if not isinstance(data, dict):
            raise NodeError("The node graph is not an object.")
        nodes, links = data.get("nodes", []), data.get("links", [])
        if not isinstance(nodes, list) or not isinstance(links, list):
            raise NodeError("The node graph needs lists of nodes and links.")
        if len(nodes) > MAX_NODES or len(links) > MAX_LINKS:
            raise NodeError("The node graph is too big.")
        doc = cls()
        for item in nodes:
            if not isinstance(item, dict):
                raise NodeError("A node is not an object.")
            node_id = doc.add_node(item.get("type"), item.get("id"))
            values = item.get("values", {})
            if not isinstance(values, dict):
                raise NodeError(f"{node_id}: its values are not an object.")
            for short, value in values.items():
                if short not in doc.values[node_id]:
                    raise NodeError(f"{node_id} has no value {short!r}.")
                doc.set_value(f"{node_id}.{short}", value)
            if "label" in item:
                doc.set_label(node_id, item["label"])
            if "eye" in item:
                if not isinstance(item["eye"], bool):
                    raise NodeError(f"{node_id}: its eye is true or false.")
                doc.set_eye(node_id, item["eye"])
        for item in links:
            if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ("from", "to")):
                raise NodeError("A link needs a from and a to pin.")
            node_id, _dot, short = item["to"].partition(".")
            if doc.types.get(node_id) == "merge_sketches" and short in ("a", "b", "c", "d"):
                # Merge Sketches first had four pins a-d (before its one
                # sketch pin took several wires): their wires go there.
                item = {"from": item["from"], "to": f"{node_id}.sketch"}
            if item["to"] in doc.links or (item["to"] in doc.multi and item["from"] in doc.multi[item["to"]]):
                raise NodeError("Two wires into " + item["to"] + ".")
            out, inp = doc.connect(item["from"], item["to"])
            if out != item["from"]:
                raise NodeError(f"A link goes from an output: {item['from']}.")
        return doc


def _node(pin):
    return pin.partition(".")[0]


# -- compile: the graph as 3D features ------------------------------------------

def _origin_plane(name):
    return sk.plane_basis((0.0, 0.0, 0.0), sk.ORIGIN_PLANES[name])


def _need(value, port):
    if value is None:
        raise NodeError(f"wire a {port.type} into {port.name}.")
    return value


def _number(value):
    if not math.isfinite(value) or abs(value) > MAX_VALUE:
        raise NodeError(f"the result {value:g} is out of range (at most {MAX_VALUE:g}).")
    return value


def _with_shape(sketch, entity):
    """A copy of the sketch (a value on a wire, never changed in place)
    with `entity` added: checked as the 3D sketch checks it."""
    sk.check_entity(entity)
    return {"plane": sketch["plane"], "entities": sketch["entities"] + [entity]}


def guide_points(entities, rule):
    """[[x, y]] of the guide shapes `entities`: corners (rectangles'
    corners, line / arc / spline ends), centres (circles', arcs' and
    rectangles' centres) or all; each point once, in drawing order."""
    out = []

    def add(p):
        if all(math.dist(p, q) > sk.TOLERANCE for q in out):
            out.append([float(p[0]), float(p[1])])

    for e in entities:
        kind = e["kind"]
        if rule in ("corners", "all"):
            if kind == "rect":
                (x0, y0), (x1, y1) = e["p1"], e["p2"]
                for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                    add(p)
            elif kind == "line":
                add(e["p1"])
                add(e["p2"])
            elif kind == "arc":
                for a in (e["a0"], e["a1"]):
                    add((e["c"][0] + e["r"] * math.cos(math.radians(a)), e["c"][1] + e["r"] * math.sin(math.radians(a))))
            elif kind == "spline" and not e.get("closed"):
                add(e["pts"][0])
                add(e["pts"][-1])
        if rule in ("centres", "all"):
            if kind in ("circle", "arc"):
                add(e["c"])
            elif kind == "rect":
                add(((e["p1"][0] + e["p2"][0]) / 2, (e["p1"][1] + e["p2"][1]) / 2))
    if not out:
        raise NodeError(f"the shapes have no {'points' if rule == 'all' else rule}.")
    return out


def _construction(sketch, v):
    """The Construction node's (sketch, points): the picked shapes as
    guides, copied (offset if asked) or converted in place."""
    entities = [dict(e) for e in sketch["entities"]]
    shapes = [i for i, e in enumerate(entities) if not e.get("construction")]
    if not shapes:
        raise NodeError("the sketch has no shapes to make construction (wire a Rectangle, a Circle... in).")
    picked = shapes[-1:] if v["shapes"] == "last" else shapes
    if v["keep"] == "convert":
        for i in picked:
            entities[i]["construction"] = True
    if abs(v["offset"]) >= sk.TOLERANCE:
        added = so.offset(entities, picked, v["offset"])       # new entities, the guides
    elif v["keep"] == "copy":
        added = [dict(entities[i]) for i in picked]
    else:
        added = []                                               # converted in place: no copy
    for e in added:
        e["construction"] = True
    guides = added or [entities[i] for i in picked]
    if len(entities) + len(added) > sk.MAX_ENTITIES:
        raise NodeError(f"a sketch has at most {sk.MAX_ENTITIES} shapes.")
    points = guide_points(guides, v["at"])
    return {"plane": sketch["plane"], "entities": entities + added}, _check_points(points)


def _check_points(points):
    """A points wire's value, checked: 1..MAX_POINTS finite (x, y)."""
    if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= MAX_POINTS:
        raise NodeError(f"points: 1 to {MAX_POINTS} points.")
    for p in points:
        if not isinstance(p, (list, tuple)) or len(p) != 2 or \
                not all(isinstance(c, (int, float)) and math.isfinite(c) and abs(c) <= MAX_VALUE for c in p):
            raise NodeError("points: each point is two numbers.")
    return points


def _clones(sketch, v, make):
    """The sketch with shape `make(cx, cy)` (one, or a list) added at x, y,
    or with points wired in, once at every point moved by x, y (as one
    change)."""
    points = [(0.0, 0.0)] if v.get("points") is None else _check_points(v["points"])
    if len(sketch["entities"]) + len(points) > sk.MAX_ENTITIES:
        raise NodeError(f"a sketch has at most {sk.MAX_ENTITIES} shapes.")
    added = []
    for px, py in points:
        made = make(px + v["x"], py + v["y"])
        for entity in made if isinstance(made, list) else [made]:
            sk.check_entity(entity)
            added.append(entity)
    if len(sketch["entities"]) + len(added) > sk.MAX_ENTITIES:
        raise NodeError(f"a sketch has at most {sk.MAX_ENTITIES} shapes.")
    return {"plane": sketch["plane"], "entities": sketch["entities"] + added}


_PLANE_TOL = 1e-6


def _merge(sketches):
    """The shapes of `sketches` in one sketch on the first one's plane;
    each shape once."""
    plane = sketches[0]["plane"]
    for other in sketches[1:]:
        if any(abs(a - b) > _PLANE_TOL for key in ("origin", "normal", "xdir")
               for a, b in zip(plane[key], other["plane"][key])):
            raise NodeError("the sketches are on different planes: merge sketches of one plane.")
    entities = []
    for sketch in sketches:
        for entity in sketch["entities"]:
            if entity not in entities:
                entities.append(entity)
    if len(entities) > sk.MAX_ENTITIES:
        raise NodeError(f"a sketch has at most {sk.MAX_ENTITIES} shapes.")
    return {"plane": plane, "entities": entities}


def _rect_corners(sketch, first, v):
    """The rectangles added from entity `first` on with their corners
    rounded (fillet) or bevelled (chamfer), as a Sketch Fillet / Chamfer
    on them would: all of them, or a Corner Selection's (numbered 1-4 per
    rectangle, counter-clockwise from the bottom left); the sketch as it
    is when both sizes are 0."""
    fillet, chamfer = v.get("fillet") or 0.0, v.get("chamfer") or 0.0
    if fillet and chamfer:
        raise NodeError("fillet or chamfer: set one of the two (the other 0).")
    if not (fillet or chamfer):
        return sketch
    points = []
    for entity in sketch["entities"][first:]:
        (x1, y1), (x2, y2) = entity["p1"], entity["p2"]
        points += [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    picked = v.get("selection")
    if isinstance(picked, dict) and picked.get("rule") == "numbers":
        numbers = parse_numbers(picked.get("numbers") or "")
        if not numbers:
            raise NodeError("selection: type the corner numbers (1 to 4 for one rectangle).")
        if numbers[-1] > len(points):
            raise NodeError(f"selection: corner {numbers[-1]}: this node has {len(points)} corners.")
        points = [points[n - 1] for n in numbers]
    if len(points) > so.MAX_CORNERS:
        raise NodeError(f"fillet / chamfer: at most {so.MAX_CORNERS} corners (fewer points wired in).")
    drawn = sk.Sketch(sketch["plane"], sketch["entities"])
    try:
        out = so.round_corners(drawn, points, fillet or chamfer, "fillet" if fillet else "chamfer")
    except ValueError as exc:
        raise NodeError(f"{'fillet' if fillet else 'chamfer'}: {exc}") from None
    return {"plane": sketch["plane"], "entities": out.to_dict()["entities"]}


def _evaluate(node_id, node_type, v, features, doc=None):
    """The outputs ({name: value}) of one node from its inputs `v`; an
    Extrude also appends its feature."""
    ports = {p.name: p for p in CATALOG[node_type].inputs}
    if node_type == "number":
        return {"out": v["value"]}
    if node_type in ("add", "subtract", "multiply", "divide"):
        a, b = v["a"], v["b"]
        if node_type == "divide" and abs(b) < 1e-12:
            raise NodeError("b is 0: nothing can be divided by 0.")
        result = {"add": a + b, "subtract": a - b, "multiply": a * b}.get(node_type)
        return {"result": _number(a / b if result is None else result)}
    if node_type in ("plane_xy", "plane_xz", "plane_yz"):
        return {"plane": _origin_plane(node_type[-2:].upper())}
    if node_type == "offset_plane":
        plane = _need(v["plane"], ports["plane"])
        n = plane["normal"]
        origin = [plane["origin"][k] + v["distance"] * n[k] for k in range(3)]
        return {"result": {"origin": origin, "normal": list(n), "xdir": list(plane["xdir"])}}
    if node_type == "sketch":
        return {"sketch": {"plane": _need(v["plane"], ports["plane"]), "entities": []}}
    if node_type == "rectangle":
        sketch = _need(v["sketch"], ports["sketch"])
        w, h = v["width"] / 2, v["height"] / 2
        result = _clones(sketch, v, lambda x, y: {"kind": "rect", "p1": [x - w, y - h], "p2": [x + w, y + h]})
        return {"result": _rect_corners(result, len(sketch["entities"]), v)}
    if node_type == "circle":
        sketch = _need(v["sketch"], ports["sketch"])
        # The ring: a second circle that much bigger (ring > 0, outside)
        # or smaller (ring < 0, inside: it can't reach the centre).
        r, ring = v["diameter"] / 2, v.get("ring") or 0.0
        if ring and -ring >= r:
            raise NodeError(f"ring: {format_value(ring)} leaves no hole in a {format_value(v['diameter'])} "
                            f"circle: keep it above {format_value(-r)}.")

        def make(x, y):
            circle = {"kind": "circle", "c": [x, y], "r": r}
            return [circle, {"kind": "circle", "c": [x, y], "r": r + ring}] if ring else circle
        return {"result": _clones(sketch, v, make)}
    if node_type == "merge_sketches":
        sketches = [s for s in v["sketch"] or () if s is not None]
        if not sketches:
            raise NodeError("wire one or more sketches into sketch.")
        return {"result": _merge(sketches)}         # one wire: that sketch, as it is
    if node_type == "construction":
        result, points = _construction(_need(v["sketch"], ports["sketch"]), v)
        return {"result": result, "points": points}
    if node_type in ("corner_selection", "edge_selection"):
        rule = v["corners" if node_type == "corner_selection" else "edges"]
        numbers = v["numbers"] or ""
        if rule == "numbers" and not parse_numbers(numbers):
            raise NodeError("type the numbers (the 3D view's 123 button shows them).")
        return {"selection": {"rule": rule, "numbers": numbers}}
    if node_type in ("sketch_fillet", "sketch_chamfer"):
        sketch = _need(v["sketch"], ports["sketch"])
        drawn = sk.Sketch(sketch["plane"], sketch["entities"])
        rule, numbers = _selection(v, "corners")
        points = [p for p, _shape in pick_corners(drawn, rule, numbers)]
        kind, size = ("fillet", v["radius"]) if node_type == "sketch_fillet" else ("chamfer", v["distance"])
        out = so.round_corners(drawn, points, size, kind)
        return {"result": {"plane": sketch["plane"], "entities": out.to_dict()["entities"]}}
    if node_type in ("fillet", "chamfer"):
        body = _need(v["body"], ports["body"])
        edges, numbers_text = _selection(v, "edges")
        rule = {"body": body, "edges": edges}
        if edges == "numbers":
            numbers = parse_numbers(numbers_text)
            if not numbers:
                raise NodeError("type the edge numbers (the 3D view's Numbers button shows them).")
            rule["numbers"] = numbers
        elif edges != "all":
            source = source_extrude(doc, node_id) if doc is not None else None
            if source is None:
                raise NodeError(f"edges {edges} needs an Extrude wired into body (directly or through "
                                "Fillet / Chamfer nodes).")
            rule["of"] = source
        if v["shapes"] is not None and edges != "numbers":
            rule["shapes"] = _rule_shapes(v["shapes"])
        kind = node_type
        feature = {"type": kind, "size": v["radius" if kind == "fillet" else "distance"], "rule": rule,
                   "name": doc.label(node_id) if doc is not None else node_id, "node": node_id}
        if doc is not None and doc.eye(node_id) is False:
            feature["hidden"] = True
        features.append(feature)
        return {"result": body}
    if node_type == "extrude":
        sketch = _need(v["sketch"], ports["sketch"])
        mode = "new" if v["target"] is None else v["operation"]
        label = doc.label(node_id) if doc is not None else node_id
        feature = sk.extrude_feature(sk.Sketch(sketch["plane"], sketch["entities"]), v["distance"], mode,
                                     name=label, body=node_id if mode == "new" else "")
        # The node that made it (the Browser's node mark; its name can be
        # changed), and its eye: off suppresses it, as the Browser's eye.
        feature["node"] = node_id
        if doc is not None and doc.eye(node_id) is False:
            feature["hidden"] = True
        features.append(feature)
        # The body on the wire: the one this extrude made, or the target
        # it changed (the kernel joins or cuts the bodies it touches).
        return {"body": node_id if mode == "new" else v["target"]}
    if node_type in ("combine_bodies", "part"):
        names = list(dict.fromkeys(b for b in v["body"] or () if b is not None))
        if not names:
            raise NodeError("wire a body into body.")
        feature = {"type": "combine", "bodies": names, "body": node_id,
                   "name": doc.label(node_id) if doc is not None else node_id, "node": node_id}
        if node_type == "part":
            feature["part"] = True          # the part's own body, not a feature to list
        elif doc is not None and doc.eye(node_id) is False:
            feature["hidden"] = True        # eye off: the bodies stay apart
        features.append(feature)
        return {"result": node_id} if node_type == "combine_bodies" else {}
    raise NodeError(f"no way to work out a {node_type} node.")


def _rule_shapes(sketch):
    """The shapes a Fillet / Chamfer keeps its edges over (the sketch
    wired into its shapes): its plane and its drawn (not construction)
    shapes, as the worker checks them."""
    entities = [e for e in sketch["entities"]
                if not e.get("construction") and e.get("kind") in ("line", "rect", "circle", "arc")]
    if not entities:
        raise NodeError("shapes: the sketch wired in has no lines, rectangles, circles or arcs.")
    return {"plane": sketch["plane"], "entities": entities}


def _selection(v, option):
    """(rule, numbers text) of a Fillet / Chamfer node: a Selection node's
    wired into `selection` wins over the node's own `option` / numbers."""
    wired = v.get("selection")
    if isinstance(wired, dict):
        return wired["rule"], wired["numbers"]
    return v[option], v["numbers"]


def pick_corners(drawn, rule, numbers_text):
    """The corners [(point, shape)] a Sketch Fillet / Chamfer takes from
    sketch `drawn`: all, the last shape's, or by number (1 is the first of
    sketch_ops.corners, the order the Numbers button shows)."""
    found = so.corners(drawn)
    if not found:
        raise NodeError("the sketch has no corners (two lines meeting, or a rectangle).")
    if rule == "all":
        return found
    if rule == "last":
        shape = None
        for index in range(len(drawn.entities) - 1, -1, -1):
            if not drawn.entities[index].get("construction"):
                shape = so._entity_shape(drawn, found, index)
                break
        picked = [(p, sh) for p, sh in found if shape is not None and sh == shape]
        if not picked:
            raise NodeError("the last shape wired in has no corners (a circle?).")
        return picked
    numbers = parse_numbers(numbers_text)
    if not numbers:
        raise NodeError("type the corner numbers (the 3D view's Numbers button shows them).")
    if numbers[-1] > len(found):
        raise NodeError(f"corner {numbers[-1]}: the sketch has {len(found)} corner{'s' if len(found) != 1 else ''}.")
    return [found[n - 1] for n in numbers]


def source_extrude(doc, node_id):
    """The Extrude whose body comes into node `node_id`'s body input,
    through any Fillet / Chamfer nodes between; None."""
    seen = set()
    while node_id not in seen:
        seen.add(node_id)
        link = doc.links.get(f"{node_id}.body")
        if link is None:
            return None
        node_id = _node(link)
        node_type = doc.types.get(node_id)
        if node_type == "extrude":
            return node_id
        if node_type not in ("fillet", "chamfer"):
            return None
    return None


def compile_model3d(doc):
    """The 3D features (model3d) the graph makes, in dependency order;
    NodeError naming the node when one can't be worked out (an input not
    wired, a wired number out of the input's range, a shape that doesn't
    fit, a sketch with no closed shape to extrude)."""
    return _run(doc, strict=True)[1]


def working_model3d(doc):
    """The 3D features of the nodes that can be worked out now (a node
    that can't, and the nodes after it, left out): the part while the
    graph has a problem."""
    return _run(doc, strict=False)[1]


def node_outputs(doc):
    """{output pin: value} for every node that can be worked out now; a
    node that can't (an input not wired yet...) is left out, and so are
    the nodes after it. For showing a graph being wired (the sketch of
    the selected node in the 3D view), never for the part."""
    return _run(doc, strict=False)[0]


def sketch_of(doc, node_id, outputs=None):
    """The sketch {"plane", "entities"} a node makes (Sketch, a shape) or
    takes (Extrude), as far as the graph can be worked out; None."""
    if node_id not in doc.types:
        return None
    outputs = node_outputs(doc) if outputs is None else outputs
    spec = CATALOG[doc.types[node_id]]
    for port in spec.outputs:
        if port.type == "sketch":
            return outputs.get(f"{node_id}.{port.name}")
    for port in spec.inputs:
        pin = f"{node_id}.{port.name}"
        if port.type == "sketch" and pin in doc.links:
            return outputs.get(doc.links[pin])
        if port.type == "sketch" and doc.multi.get(pin):
            return outputs.get(doc.multi[pin][0])
    return None


def _run(doc, strict):
    """(outputs, features): the graph worked out in order. strict: the
    first node that fails raises NodeError naming it; else it is skipped."""
    outputs, features = {}, []
    for node_id in doc.order():
        node_type = doc.types[node_id]
        v = {}
        try:
            for port in CATALOG[node_type].inputs:
                pin = f"{node_id}.{port.name}"
                if port.multi:
                    sources = doc.multi.get(pin, [])
                    if not strict and any(o not in outputs for o in sources):
                        raise NodeError("its input isn't worked out")
                    v[port.name] = [outputs[o] for o in sources]
                elif pin in doc.links:
                    if not strict and doc.links[pin] not in outputs:
                        raise NodeError("its input isn't worked out")
                    value = outputs[doc.links[pin]]
                    # A wired number meets the input's range as a typed one.
                    v[port.name] = check_value(port, value) if port.type == "number" else value
                else:
                    v[port.name] = doc.values[node_id].get(port.name)
            for name, value in _evaluate(node_id, node_type, v, features, doc).items():
                outputs[f"{node_id}.{name}"] = value
        except ValueError as exc:            # NodeError, or the sketch's own checks
            if strict:
                raise NodeError(f"{node_id}: {exc}") from None
        except (TypeError, KeyError):
            if strict:
                raise
    return outputs, features

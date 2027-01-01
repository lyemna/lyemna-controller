# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""User Data: named values (slider, number field, − / + buttons, checkbox,
choice) of a node-made part, so its sizes and options are changed from a
panel instead of the graph (no Qt here; the panel is user_data_panel.py).

A number is a card of its own on the graph: a Number node whose value the
control sets, wired into every input that takes it ("width = Width" on
those). A control saved on a node's own input (before 0.63.0) gets that
Number when the part is read (adopt). An option has no wires: its control
stays on its input.

A control is saved in the graph entry of the part's model3d
({"type": "nodes", ..., "user_data": [control, ...]}) and is plain JSON:

    {"pin": "number1.value", "kind": "slider", "label": "Width",
     "min": 0.01, "max": 100, "step": 1}          slider / stepper
    {"pin": ..., "kind": "number", "label": ...}  a typed value
    {"pin": ..., "kind": "checkbox", "label": ..., "off": 10, "on": 20}
    {"pin": "extrude1.operation", "kind": "choice", "label": ...}

and, on any of them, "group": "Holes" (the panel shows a group's controls
together) and "color": 0-6 (theme.USER_DATA_COLORS; none: the theme's
accent). A group has one colour: its controls all carry it.

A control sets the input's own value (DesignNodes.set_value, checked
there); an input with a wire into it takes the wire's value, so its
control shows "wired" and does nothing.
"""

import math

from . import design_nodes as dn

NUMBER_KINDS = ("slider", "number", "stepper", "checkbox")
OPTION_KINDS = ("choice", "checkbox")
KIND_TITLES = {"slider": "Slider", "number": "Number field", "stepper": "− / + buttons",
               "checkbox": "Checkbox", "choice": "Choice list"}
MAX_CONTROLS = 50
MAX_LABEL = 40
COLORS = 7                      # theme.USER_DATA_COLORS has this many


class UserDataError(ValueError):
    pass


def kinds_for(port_type):
    """The controls an input of this type can have ((), when none)."""
    return NUMBER_KINDS if port_type == "number" else OPTION_KINDS if port_type == "option" else ()


def input_port(doc, pin):
    """The input Port of `pin` ("node.short"); UserDataError when it isn't
    an input a control can set (a number or an option)."""
    try:
        port, is_out = doc.port(pin)
    except dn.NodeError as exc:
        raise UserDataError(str(exc)) from None
    if is_out or port.type not in ("number", "option"):
        raise UserDataError(f"{pin}: only a number or option input can be in User Data.")
    return port


def current_value(doc, pin):
    node, short = pin.split(".", 1)
    port = input_port(doc, pin)
    value = doc.values.get(node, {}).get(short)
    return port.default if value is None else value


def _nice(value):
    """A round number at least `value` (1, 2, 5 x 10^n)."""
    if value <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(value))
    for step in (1, 2, 5, 10):
        if step * power >= value:
            return float(step * power)
    return float(10 * power)


def new_control(doc, pin, kind, label=None):
    """A control of `kind` for input `pin`, with a range around its value."""
    port = input_port(doc, pin)
    if kind not in kinds_for(port.type):
        raise UserDataError(f"A {port.type} input can't have a {KIND_TITLES.get(kind, kind)}.")
    node, short = pin.split(".", 1)
    title = dn.CATALOG[doc.types[node]].title
    control = {"pin": pin, "kind": kind, "label": (label or f"{title} {short}")[:MAX_LABEL]}
    value = current_value(doc, pin)
    if port.type == "option":
        if kind == "checkbox":
            others = [o for o in port.options if o != value]
            control.update(off=value, on=others[0] if others else value)
        return control
    value = float(value)
    span = _nice(max(abs(value) * 2, 10.0))
    low = max(port.low, 0.0 if port.low >= 0 else -span)
    high = min(port.high, span)
    if kind in ("slider", "stepper"):
        control.update(min=low, max=high, step=1.0 if span >= 20 else 0.1)
    elif kind == "checkbox":
        on = value * 2 if value else min(10.0, high)
        control.update(off=value, on=min(on, high))
    return check_control(doc, control)


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or abs(value) > dn.MAX_VALUE:
        raise UserDataError(f"{what}: not a number.")
    return float(value)


def check_control(doc, raw):
    """A control as saved, checked against the graph (its pin, kind,
    range); UserDataError otherwise. Its values are checked by the input
    when they are set."""
    if not isinstance(raw, dict):
        raise UserDataError("A User Data control isn't an object.")
    pin = raw.get("pin")
    if not isinstance(pin, str) or "." not in pin:
        raise UserDataError("A User Data control has no input.")
    port = input_port(doc, pin)
    kind = raw.get("kind")
    if kind not in kinds_for(port.type):
        raise UserDataError(f"{pin}: unknown control {kind!r}.")
    label = raw.get("label")
    label = label.strip()[:MAX_LABEL] if isinstance(label, str) and label.strip() else pin
    control = {"pin": pin, "kind": kind, "label": label}
    group = raw.get("group")
    if group is not None:
        group = check_group(group)
        if group:
            control["group"] = group
    color = raw.get("color")
    if color is not None:
        if isinstance(color, bool) or not isinstance(color, int) or not 0 <= color < COLORS:
            raise UserDataError(f"{label}: unknown colour {color!r}.")
        control["color"] = color
    if kind in ("slider", "stepper"):
        low = _number(raw.get("min"), f"{label}: min")
        high = _number(raw.get("max"), f"{label}: max")
        step = _number(raw.get("step"), f"{label}: step")
        if not low < high:
            raise UserDataError(f"{label}: min must be under max.")
        if not 0 < step <= high - low:
            raise UserDataError(f"{label}: step must be above 0 and at most max − min.")
        control.update(min=low, max=high, step=step)
    elif kind == "checkbox":
        for key in ("off", "on"):
            value = raw.get(key)
            if port.type == "number":
                value = _number(value, f"{label}: {key}")
            elif value not in port.options:
                raise UserDataError(f"{label}: {key} must be one of {', '.join(port.options)}.")
            control[key] = value
    return control


def check_group(text):
    """A group's name, trimmed ("" for none); UserDataError for a bad one."""
    if not isinstance(text, str):
        raise UserDataError("A group's name is text.")
    text = text.strip()
    if len(text) > MAX_LABEL or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise UserDataError(f"A group's name is up to {MAX_LABEL} plain characters.")
    return text


def groups(controls):
    """{group: its colour or None}, in the order they appear."""
    out = {}
    for control in controls:
        if "group" in control:
            out.setdefault(control["group"], control.get("color"))
    return out


def one_color_a_group(controls, colors=None):
    """`controls`, each in a group with that group's colour (`colors`, else
    its first control's)."""
    colors = {**groups(controls), **(colors or {})}
    out = []
    for control in controls:
        if "group" in control:
            control = {k: v for k, v in control.items() if k != "color"}
            if colors[control["group"]] is not None:
                control["color"] = colors[control["group"]]
        out.append(control)
    return out


def replace_control(doc, controls, pin, kind, new):
    """`controls` with the one on (`pin`, `kind`) replaced by `new`
    (checked), or removed for None. The colour `new` has is its whole
    group's. Its Number node takes its name."""
    out, colors = [], {}
    for control in controls:
        if (control["pin"], control["kind"]) != (pin, kind):
            out.append(control)
        elif new is not None:
            new = check_control(doc, new)
            if "group" in new:
                colors[new["group"]] = new.get("color")
            out.append(new)
    label = new["label"] if new is not None else \
        next((c["label"] for c in controls if (c["pin"], c["kind"]) == (pin, kind)), None)
    number = source_number(doc, pin)
    if number is not None and label:
        # The card's own name, kept when it leaves User Data.
        _name_node(doc, number, label)
    return one_color_a_group(out, colors)


def _name_node(doc, node, label):
    try:
        doc.set_label(node, label)
    except dn.NodeError:
        pass        # a name the node can't take: it keeps its own


def load_controls(raw, doc):
    """The saved controls that still fit the graph (a control whose node
    was removed is dropped), at most MAX_CONTROLS."""
    controls, seen = [], set()
    for item in (raw if isinstance(raw, list) else [])[:MAX_CONTROLS]:
        try:
            control = check_control(doc, item)
        except UserDataError:
            continue
        key = (control["pin"], control["kind"])
        if key not in seen:
            seen.add(key)
            controls.append(control)
    return one_color_a_group(controls)


def add_control(controls, control):
    """`controls` with `control` added (or replacing the same pin's same
    kind); UserDataError past MAX_CONTROLS."""
    out = [c for c in controls if (c["pin"], c["kind"]) != (control["pin"], control["kind"])]
    if len(out) >= MAX_CONTROLS:
        raise UserDataError(f"At most {MAX_CONTROLS} User Data controls.")
    return out + [control]


def card_size(node_type):
    """About the size (w, h) of a node's card on the canvas."""
    spec = dn.CATALOG[node_type]
    return 230.0, 38.0 + 22.0 * max(len(spec.inputs), len(spec.outputs), 1)


def free_place(doc, positions, near):
    """Where a new Number card goes: left of node `near`, at the first
    height where it covers no other card."""
    x0, y0 = positions.get(near, (0.0, 0.0))
    w, h = card_size("number")
    x = x0 - w - 60.0
    taken = [(px, py, *card_size(doc.types[n])) for n, (px, py) in positions.items() if n in doc.types]

    def free(y):
        return all(x + w + 12 <= px or px + pw + 12 <= x or y + h + 12 <= py or py + ph + 12 <= y
                   for px, py, pw, ph in taken)
    step = 24.0
    for n in range(400):
        for y in (y0 + n * step, y0 - n * step):
            if free(y):
                return [x, y]
    return [x, y0]


def adopt(doc, controls, positions=None):
    """Give every number control on a node's own input a Number node of
    its own in front of that input (number_for): (controls, the nodes
    made). An input a wire feeds keeps its control, which does nothing.
    With `positions` ({node: [x, y]}, changed here) the new cards are
    placed. The same graph gives the same nodes each time."""
    made = []
    for pin in dict.fromkeys(c["pin"] for c in controls):
        if input_port(doc, pin).type != "number" or wired(doc, pin) or source_number(doc, pin) is not None:
            continue
        try:
            controls, number = number_for(doc, controls, pin)
        except dn.NodeError:
            break                       # the graph is full: they work as they are
        made.append(number)
        if positions is not None and pin.split(".", 1)[0] in positions:
            positions[number] = free_place(doc, positions, pin.split(".", 1)[0])
    return controls, made


def number_for(doc, controls, pin):
    """A new Number node in front of input `pin`, holding its value, named
    as its control; the input's controls move to the Number's value (every
    one: left there, they would only show "wired"). (controls, number);
    NodeError (the graph as it was) at the graph's limits."""
    number = doc.add_node("number")
    try:
        doc.set_value(f"{number}.value", current_value(doc, pin))
        doc.connect(f"{number}.out", pin)
    except dn.NodeError:
        doc.remove_node(number)
        raise
    label = next((c["label"] for c in controls if c["pin"] == pin), None)
    if label:
        _name_node(doc, number, label)
    return [dict(c, pin=f"{number}.value") if c["pin"] == pin else c for c in controls], number


def fed_by(doc, controls):
    """{input: control} of the inputs a User Data value is wired into, and
    of the options set by one (on their own input)."""
    by_pin = {}
    for control in controls:
        by_pin.setdefault(control["pin"], control)
    out = {pin: c for pin, c in by_pin.items() if input_port(doc, pin).type == "option"}
    for inp, source in doc.links.items():
        control = by_pin.get(source.split(".", 1)[0] + ".value")
        if control is not None and source_number(doc, control["pin"]) is not None:
            out[inp] = control
    return out


def set_value(doc, pin, value):
    """Set a control's input, refused (NodeError) when an input wired to
    its Number can't take the value: said at once, instead of a part with
    that node missing."""
    port = input_port(doc, pin)
    checked = dn.check_value(port, value)
    number = source_number(doc, pin)
    if number is not None:
        for inp, out in doc.links.items():
            if out == f"{number}.out":
                node, short = inp.split(".", 1)
                try:
                    dn.check_value(doc.port(inp)[0], checked)
                except dn.NodeError as exc:
                    raise dn.NodeError(f"{doc.label(node)}, {short}: {exc}") from None
    doc.set_value(pin, checked)


def wired(doc, pin):
    """True when a wire feeds `pin` (its control does nothing then)."""
    return pin in doc.links


def snap(control, value):
    """A slider / stepper value on a multiple of its step (round numbers,
    not counted from a min of 0.01), within its range."""
    low, high, step = control["min"], control["max"], control["step"]
    value = round(float(value) / step) * step
    return round(min(high, max(low, value)), 6)


def source_number(doc, pin):
    """The Number node whose value input `pin` is ("number1.value"), else
    None."""
    node, short = pin.split(".", 1)
    return node if doc.types.get(node) == "number" and short == "value" else None


def shared_controls(doc, controls, target):
    """The number controls whose value input `target` can take as well
    (share_control): not `target`'s own, not one whose input takes a wire
    (it does nothing), one entry per input."""
    try:
        if input_port(doc, target).type != "number":
            return []
    except UserDataError:
        return []
    out, seen = [], set()
    for control in controls:
        pin = control["pin"]
        number = source_number(doc, pin)
        if number is not None and (doc.links.get(target) == f"{number}.out"
                                   or target.split(".", 1)[0] == number):
            continue                    # it takes that value already
        if pin == target or pin in seen or control["kind"] not in NUMBER_KINDS:
            continue
        if input_port(doc, pin).type != "number" or wired(doc, pin):
            continue
        seen.add(pin)
        out.append(control)
    return out


def share_control(doc, controls, control_pin, target):
    """Wire User Data control `control_pin`'s value into input `target` as
    well, so one value sets both (an Extrude's distance and the Offset
    Plane that starts where the Extrude ends). The value has to come out
    of a node to be wired: a control on a node's input (extrude1.distance)
    gets a Number node in front of that input, holding its value, named
    as the control, and the control moves to the Number's value. Returns
    (controls, number node, the Number made or None); NodeError /
    UserDataError when refused. The caller places a new Number."""
    control = next((c for c in controls if c["pin"] == control_pin and c["kind"] in NUMBER_KINDS), None)
    if control is None:
        raise UserDataError(f"No User Data value on {control_pin}.")
    if input_port(doc, target).type != "number" or input_port(doc, control_pin).type != "number":
        raise UserDataError("Only a number input can take a User Data value.")
    if target == control_pin:
        raise UserDataError("That input is the value's own.")
    made = None
    number = source_number(doc, control_pin)
    if number is None:
        feeds = doc.links.get(control_pin)
        if feeds is not None:
            raise UserDataError(f"{control_pin} takes a wire: its User Data value does nothing.")
        controls, number = number_for(doc, controls, control_pin)
        made = number
    doc.connect(f"{number}.out", target)
    return controls, number, made

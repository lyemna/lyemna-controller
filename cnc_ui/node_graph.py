# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A graph of nodes and wires (no Qt): the model the node canvas
(widgets/node_canvas.py) draws, shared by every node editor (the HAL
section's, hal_graph.py; others to come).

A Graph has nodes, each with pins (inputs on the left, outputs on the
right), and signals: a signal links one writing pin to the pins that
read it, drawn as wires. A node may be drawn as several cards: split in
its inputs and outputs (SPLIT_IN / SPLIT_OUT), and instances (more whole
cards of it, INSTANCE_SEP). Containers draw some nodes as one card. The
layout functions place the cards by signal flow.
"""

import re
from dataclasses import dataclass, field

SIG_PREFIX = "sig:"          # Input / Output nodes' names and their one pin
GROUP_COLORS = 7             # theme.HAL_GROUP_COLORS has this many
MAX_REROUTES = 20            # rerouters on one signal's wire
MAX_INSTANCES = 6            # extra cards (instances) of one node
# Monitor cards (layout "monitors"): at most this many; a Lamp is one of
# LAMP_COLORS.
MAX_MONITORS = 50
LAMP_COLORS = ("red", "yellow", "green", "blue", "white")
_NATURAL = re.compile(r"(\d+)")


# -- the graph --------------------------------------------------------------

@dataclass
class Pin:
    name: str
    node: str
    short: str
    type: str = None
    dir: str = None
    sure: bool = False       # type and direction from the catalog or live HAL
    value: str = None        # setp: the value the file gives it
    signal: str = None
    # The running HAL's value (Live values), apart from `value`: a live
    # value is not a setp, so the pin stays unused (it can be hidden, it
    # has no value to clear) and its value shows in a live box.
    live: str = None
    # An input that takes several wires (a design node's Merge Sketches):
    # drawn as small dots joined into one (n to one). HAL pins never are.
    multi: bool = False


@dataclass
class Node:
    name: str
    comp: str = None         # catalog component, or None
    kind: str = "comp"       # "comp", "input" or "output"
    pins: dict = field(default_factory=dict)    # short -> Pin, in order
    file: int = None         # file it first appears in
    thread: str = None
    loaded: bool = False     # made by a loadrt in these files
    label: str = None        # a name to show in place of `name` (a design node's)

    @property
    def title(self):
        if self.label:
            return self.label
        return self.name[len(SIG_PREFIX):] if self.kind != "comp" else self.name


@dataclass
class Signal:
    name: str
    type: str = None
    pins: list = field(default_factory=list)
    value: str = None
    file: int = None
    live_only: bool = False

    def writers(self, graph):
        return [p for p in self.pins if graph.pins[p].dir in ("out", "io")]

    def readers(self, graph):
        return [p for p in self.pins if graph.pins[p].dir not in ("out", "io")]


@dataclass
class Problem:
    level: str               # "error" or "warning"
    text: str
    kind: str = ""           # what to select: "node", "pin" or "signal"
    target: str = ""


@dataclass
class Graph:
    nodes: dict = field(default_factory=dict)
    pins: dict = field(default_factory=dict)
    signals: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)

    def wires(self):
        """(signal, from pin, to pin) for every wire to draw: the writer
        (or, with no writer, the signal's first pin) to each other pin."""
        out = []
        for sig in self.signals.values():
            writers = sig.writers(self)
            source = writers[0] if writers else (sig.pins[0] if sig.pins else None)
            for pin in sig.pins:
                if pin != source:
                    out.append((sig.name, source, pin))
        return out


def natural_key(text):
    """Sort key putting din-2 before din-10."""
    return [int(part) if part.isdigit() else part for part in _NATURAL.split(text)]


def _item_key(item):
    """Steady order for layout items: node names, or (key, title) groups."""
    return natural_key(item if isinstance(item, str) else str(item[0]))


def _flow_order(nodes, weight):
    """A left-to-right order of `nodes` that leaves as few wires as
    possible pointing backwards (Eades-Lin-Smyth greedy feedback arc set,
    weighted by wires): nodes only written to go right, nodes only read
    from go left, else the node whose outputs outweigh its inputs most.
    `weight`: {(a, b): wires from a to b}."""
    outs = {n: {} for n in nodes}
    ins = {n: {} for n in nodes}
    for (a, b), w in weight.items():
        outs[a][b] = w
        ins[b][a] = w
    left, right, alive = [], [], set(nodes)

    def drop(n):
        alive.discard(n)
        for m in outs[n]:
            ins[m].pop(n, None)
        for m in ins[n]:
            outs[m].pop(n, None)
    while alive:
        changed = True
        while changed:
            changed = False
            for n in sorted(alive, key=_item_key):
                if not outs[n]:
                    right.append(n)
                    drop(n)
                    changed = True
                elif not ins[n]:
                    left.append(n)
                    drop(n)
                    changed = True
        if alive:
            n = max(sorted(alive, key=_item_key),
                    key=lambda m: sum(outs[m].values()) - sum(ins[m].values()))
            left.append(n)
            drop(n)
    return left + right[::-1]


# A node can be drawn as two cards, its inputs and its outputs (split):
# when two nodes read each other (lcec.0.0 <-> cia402.0) no order of
# whole cards lets every wire run left to right, but "cia402.0 out ->
# lcec.0.0 -> cia402.0 in" does. Card ids: the node name, or the name and
# one of these suffixes (a space never appears in a HAL name).
SPLIT_IN, SPLIT_OUT = " (in)", " (out)"
_SPLIT_WEIGHT = 0.5     # a split node's in -> out: weaker than any wire


# A node may also have instances: more whole cards of the same node,
# drawn elsewhere (in another group), so its wires there stay short. Each
# wire is drawn to the nearest copy of its pins. Card id: the node name,
# INSTANCE_SEP and the instance number (2, 3...).
INSTANCE_SEP = " #"
_INSTANCE = re.compile(r" #(\d{1,2})$")


def instance_card(node, number):
    return f"{node}{INSTANCE_SEP}{number}"


def instance_number(card):
    """2, 3... for an instance card, None for a node's own card(s)."""
    m = _INSTANCE.search(card)
    return int(m.group(1)) if m else None


def card_node(card):
    """The node a card shows."""
    m = _INSTANCE.search(card)
    if m:
        return card[:m.start()]
    for suffix in (SPLIT_IN, SPLIT_OUT):
        if card.endswith(suffix):
            return card[:-len(suffix)]
    return card


def pin_card(pin, split):
    """The card a pin is drawn on, `split` the split nodes."""
    if pin.node not in split:
        return pin.node
    return pin.node + (SPLIT_OUT if pin.dir == "out" else SPLIT_IN)


def cards(graph, split=(), names=None, instances=None):
    """[(card, node, side)] side "both", "in" or "out": one card per node,
    two for a split node (only the halves with pins), then its instances
    ({node: count}, whole cards)."""
    out = []
    instances = instances or {}
    for name, node in graph.nodes.items():
        if names is not None and name not in names:
            continue
        if name not in split:
            out.append((name, name, "both"))
        else:
            has_out = any(p.dir == "out" for p in node.pins.values())
            has_in = any(p.dir != "out" for p in node.pins.values())
            if has_in or not has_out:
                out.append((name + SPLIT_IN, name, "in"))
            if has_out:
                out.append((name + SPLIT_OUT, name, "out"))
        for number in range(2, 2 + min(instances.get(name, 0), MAX_INSTANCES)):
            out.append((instance_card(name, number), name, "both"))
    return out


def instance_counts(cards_):
    """{node: number of instances} among card ids."""
    counts = {}
    for card in cards_:
        if instance_number(card) is not None:
            node = card_node(card)
            counts[node] = counts.get(node, 0) + 1
    return counts


def plan_instances(graph, family_of, limit=MAX_INSTANCES):
    """{node: [family, ...]}: the groups each node gets an instance in, so
    that wires between groups become short wires inside one. For each
    wire between two groups the end that links the most groups (a hub:
    motion, halui) gets the instance, in the other end's group; a tie
    goes to the writer. At most `limit` per node, the groups with the
    most wires first."""
    links = {}
    for _sig, a, b in graph.wires():
        pa, pb = graph.pins[a], graph.pins[b]
        fa, fb = family_of.get(pa.node), family_of.get(pb.node)
        if fa is None or fb is None or fa == fb:
            continue
        links.setdefault(pa.node, set()).add(fb)
        links.setdefault(pb.node, set()).add(fa)
    wanted = {}
    for _sig, a, b in graph.wires():
        pa, pb = graph.pins[a], graph.pins[b]
        if pa.dir != "out":
            pa, pb = pb, pa
        fa, fb = family_of.get(pa.node), family_of.get(pb.node)
        if fa is None or fb is None or fa == fb:
            continue
        if len(links[pb.node]) > len(links[pa.node]):
            node, family = pb.node, fa
        else:
            node, family = pa.node, fb
        per = wanted.setdefault(node, {})
        per[family] = per.get(family, 0) + 1
    out = {}
    for node, per in wanted.items():
        best = sorted(per, key=lambda f: (-per[f], _item_key(f)))[:limit]
        out[node] = sorted(best, key=_item_key)
    return out


def _card_weights(graph, split, items):
    """Flow weights between cards; a split node's in card feeds its out
    card weakly, so it sits left of it unless a loop needs otherwise."""
    weight = _flow_weights(graph, lambda pin: pin_card(pin, split), items)
    for name in split:
        a, b = name + SPLIT_IN, name + SPLIT_OUT
        if a in items and b in items:
            weight[(a, b)] = weight.get((a, b), 0) + _SPLIT_WEIGHT
    return weight


def backward_wires(graph, positions, split=()):
    """[(writer card, reader card)] for each wire whose reader isn't right
    of its writer in `positions` {card: (x, y)}."""
    out = []
    for _sig, a, b in graph.wires():
        pa, pb = graph.pins[a], graph.pins[b]
        if pa.dir != "out":
            pa, pb = pb, pa
        if pa.dir != "out":
            continue
        ca, cb = pin_card(pa, split), pin_card(pb, split)
        if ca != cb and ca in positions and cb in positions and positions[ca][0] >= positions[cb][0]:
            out.append((ca, cb))
    return out


def self_wired(graph):
    """The nodes with a wire from one of their outputs back into one of
    their own inputs (a board's button to its LED). Drawn whole, such a
    wire loops round the card; split, outputs card left of the inputs
    card, it runs straight across."""
    out = set()
    for _sig, a, b in graph.wires():
        pa, pb = graph.pins.get(a), graph.pins.get(b)
        if pa is not None and pb is not None and pa.node == pb.node:
            out.add(pa.node)
    return out


def auto_split(graph, sizes, split=(), max_splits=40):
    """The nodes to split so that as few wires as possible run backwards:
    split, one at a time, the node most of the backward wires touch, and
    keep the split only if it lowers their count. `sizes` must have every
    card a node can have (whole and both halves)."""
    split = set(split)
    tried = set()
    wired = {}
    for _sig, a, b in graph.wires():
        for name in (a, b):
            pin = graph.pins[name]
            wired.setdefault(pin.node, set()).add(pin.dir == "out")
    both = {n for n, dirs in wired.items() if dirs == {True, False}}
    back = backward_wires(graph, auto_layout(graph, sizes, split=split), split)
    for _ in range(max_splits):
        count = {}
        for ca, cb in back:
            for name in (card_node(ca), card_node(cb)):
                if name in both and name not in split and name not in tried:
                    count[name] = count.get(name, 0) + 1
        if not count:
            break
        name = max(sorted(count, key=natural_key), key=count.get)
        tried.add(name)
        trial = backward_wires(graph, auto_layout(graph, sizes, split=split | {name}), split | {name})
        if len(trial) < len(back):
            split.add(name)
            back = trial
    return split


def auto_layout(graph, sizes, gap_x=90.0, gap_y=28.0, max_height=1400.0, names=None, split=()):
    """{node: (x, y)}: columns by signal flow, a node that writes a signal
    left of the nodes that read it. HAL is full of loops (motion -> joint
    -> drive -> motion, pendant <-> halui): the order that leaves the
    fewest wires going backwards decides (_flow_order); each node then
    sits one column left of its nearest reader (a source next to what it
    feeds, not at the far left), each column ordered so wires cross
    little (barycentre sweeps) and each node placed level with the nodes
    it connects to, where there is room. A column taller than
    `max_height` wraps. Laid out by card (a split node's two halves
    apart, see SPLIT_IN). `sizes`: {card: (w, h)}; `names`: only these
    nodes (a group's), positions from (0, 0)."""
    wanted = None if names is None else set(names)
    items = [card for card, _node, _side in cards(graph, split, wanted)]
    return layered_layout(items, _card_weights(graph, split, set(items)), sizes, gap_x, gap_y, max_height)


def _flow_weights(graph, owner, items=None):
    """{(a, b): wires from a to b}, a and b the items the writing and
    reading pins belong to: `owner(pin)` (or None to leave it out), only
    those in `items` when given."""
    weight = {}
    for _sig, a, b in graph.wires():
        pa, pb = graph.pins[a], graph.pins[b]
        if pa.dir != "out":
            pa, pb = pb, pa
        if pa.dir != "out":
            continue
        na, nb = owner(pa), owner(pb)
        if na is None or nb is None or na == nb:
            continue
        if items is not None and (na not in items or nb not in items):
            continue
        weight[(na, nb)] = weight.get((na, nb), 0) + 1
    return weight


def layered_layout(nodes, weight, sizes, gap_x=90.0, gap_y=28.0, max_height=1400.0):
    """auto_layout's work on any boxes: `nodes` (keys of `sizes`),
    `weight` {(writer, reader): wires}. Also lays out the groups of
    Arrange in groups, each group one box."""
    rank = {n: i for i, n in enumerate(_flow_order(nodes, weight))}
    fsucc = {n: set() for n in nodes}
    fpred = {n: set() for n in nodes}
    neigh = {n: {} for n in nodes}
    for (a, b), w in weight.items():
        neigh[a][b] = neigh[a].get(b, 0) + w
        neigh[b][a] = neigh[b].get(a, 0) + w
        if rank[a] < rank[b]:
            fsucc[a].add(b)
            fpred[b].add(a)
    by_rank = sorted(nodes, key=rank.get)
    col = {}
    for n in by_rank:                                   # as early as the writers allow
        col[n] = 1 + max((col[p] for p in fpred[n]), default=-1)
    for n in reversed(by_rank):                         # then next to the nearest reader
        if fsucc[n]:
            col[n] = min(col[s] for s in fsucc[n]) - 1
    linked = {n for n in nodes if neigh[n]}
    if linked:
        low = min(col[n] for n in linked)
        for n in linked:
            col[n] -= low
    last = max((col[n] for n in linked), default=-1)
    for n in nodes:
        if n not in linked:
            col[n] = last + 1                           # loose nodes: a column at the right
    columns = {}
    for n in by_rank:
        columns.setdefault(col[n], []).append(n)
    keys = sorted(columns)
    # Barycentre sweeps: order each column by the mean place of its
    # neighbours in the columns already ordered.
    place = {n: i for c in keys for i, n in enumerate(columns[c])}
    for sweep in range(6):
        for c in (keys if sweep % 2 == 0 else keys[::-1]):
            side = (lambda m, c=c: col[m] < c) if sweep % 2 == 0 else (lambda m, c=c: col[m] > c)

            def centre(n, side=side):
                near = [(place[m], w) for m, w in neigh[n].items() if side(m)]
                total = sum(w for _p, w in near)
                return sum(p * w for p, w in near) / total if total else place[n]
            columns[c].sort(key=lambda n: (centre(n), place[n]))
            for i, n in enumerate(columns[c]):
                place[n] = i
    positions, x = {}, 0.0
    for c in keys:
        order = columns[c]
        stacked = sum(sizes.get(n, (200, 80))[1] + gap_y for n in order)
        y, width, top = 0.0, 0.0, 0.0
        for n in order:
            w, h = sizes.get(n, (200, 80))
            if stacked <= max_height:
                # Level with the placed nodes it connects to, if there is room.
                near = [(positions[m][1] + sizes.get(m, (200, 80))[1] / 2, k)
                        for m, k in neigh[n].items() if m in positions]
                if near:
                    want = sum(v * k for v, k in near) / sum(k for _v, k in near) - h / 2
                    y = max(y, want)
            elif y > top and y + h > max_height:
                x += width + gap_x / 2
                y, width = 0.0, 0.0
            positions[n] = (x, y)
            y += h + gap_y
            width = max(width, w)
        x += width + gap_x
    if positions:
        dy = min(y for _x, y in positions.values())
        positions = {n: (px, py - dy) for n, (px, py) in positions.items()}
    return positions


def default_family(node):
    """(key, title) of the group Arrange in groups puts `node` in, when the
    graph has no families of its own: its name's first part."""
    first = node.name.split(".")[0]
    return first, first


def group_layout(graph, sizes, pad=24.0, title_h=34.0, gap=70.0, max_height=1900.0, split=(),
                 instances=False, family_of=None):
    """Arrange in groups: (positions, groups). Each family (node_family)
    laid out by flow in a group frame; the frames laid out by flow too
    (layered_layout, each frame one box: a group left of the groups it
    feeds). Groups are layout dicts (x, y, w, h, title,
    color). With `instances`, a node wired to other groups also gets an
    instance in them (plan_instances), laid out with that group's nodes:
    the positions then have instance cards too (instance_counts)."""
    overall = auto_layout(graph, sizes, split=split)
    families = {}
    for name, node in graph.nodes.items():
        key, title = (family_of or default_family)(node)
        families.setdefault((key, title), []).append(name)
    family_of = {n: f for f, names in families.items() for n in names}
    mean_x = {}
    for card, (x, _y) in overall.items():
        mean_x.setdefault(family_of[card_node(card)], []).append(x)
    order = sorted(families, key=lambda f: (sum(mean_x[f]) / len(mean_x[f]), f[0]))
    guests = {f: [] for f in order}         # instance cards laid out in each family
    sizes = dict(sizes)
    if instances:
        for node, fams in plan_instances(graph, family_of).items():
            for number, family in enumerate(fams, start=2):
                card = instance_card(node, number)
                guests[family].append(card)
                whole = sizes.get(node) or sizes.get(node + SPLIT_IN) or (200, 80)
                sizes[card] = whole
    inner, box = {}, {}
    for family in order:
        if not guests[family]:
            inner[family] = auto_layout(graph, sizes, names=families[family], max_height=max_height * 0.8,
                                        split=split)
        else:
            members = set(families[family])
            here = {card_node(c): c for c in guests[family]}

            def owner(pin, members=members, here=here):
                if pin.node in members:
                    return pin_card(pin, split)
                return here.get(pin.node)
            items = [c for c, _n, _s in cards(graph, split, members)] + guests[family]
            weight = _flow_weights(graph, owner, set(items))
            for name in split:
                a, b = name + SPLIT_IN, name + SPLIT_OUT
                if a in items and b in items:
                    weight[(a, b)] = weight.get((a, b), 0) + _SPLIT_WEIGHT
            inner[family] = layered_layout(items, weight, sizes, max_height=max_height * 0.8)
        box[family] = (max(x + sizes.get(n, (200, 80))[0] for n, (x, y) in inner[family].items()) + 2 * pad,
                       max(y + sizes.get(n, (200, 80))[1] for n, (x, y) in inner[family].items())
                       + 2 * pad + title_h)
    # The groups themselves by flow, as big nodes: a group that feeds
    # another sits left of it.
    places = layered_layout(order, _flow_weights(graph, lambda pin: family_of.get(pin.node)), box,
                            gap, gap, max_height)
    positions, groups = {}, []
    for index, family in enumerate(order):
        x, y = places[family]
        width, height = box[family]
        groups.append({"x": x, "y": y, "w": width, "h": height, "title": family[1],
                       "color": index % GROUP_COLORS})
        for name, (nx, ny) in inner[family].items():
            positions[name] = (x + pad + nx, y + title_h + pad + ny)
    return positions, groups


# -- containers -----------------------------------------------------------------

# A container draws some nodes as one card (layout "containers"); its card
# id is CONTAINER_PREFIX + its index, and inside it the ports are drawn on
# two side panels (PORTS_IN / PORTS_OUT). Only a drawing: HAL is unchanged.
CONTAINER_PREFIX = "box:"
PORTS_IN, PORTS_OUT = "ports:in", "ports:out"
MAX_CONTAINERS = 50


def container_card(index):
    return f"{CONTAINER_PREFIX}{index}"


def container_index(card):
    """The container index of a card id, or None for any other card."""
    if isinstance(card, str) and card.startswith(CONTAINER_PREFIX) and card[len(CONTAINER_PREFIX):].isdigit():
        return int(card[len(CONTAINER_PREFIX):])
    return None


def container_ports(graph, members, extra=(), watched=(), order=()):
    """(inputs, outputs) of a container holding nodes `members`: each a
    list of (key, label, type, pin). A signal crossing its edge is a port
    ("s:" + signal; an input when its writer is outside), `pin` the inside
    pin a wire dragged from the port connects; so is a signal of its nodes
    in `watched` (a Monitor or Lamp outside shows it: the drawing reads it
    through the port, though no pin outside does); `extra` pins of its
    nodes the user picked are ports too ("p:" + pin, by the pin's
    direction). Ports keep the user's `order` (port keys, Move Up /
    Down); the others follow it by name."""
    members = set(members)
    watched = set(watched)
    inputs, outputs, done = [], [], set()
    for name, sig in graph.signals.items():
        inside = [p for p in sig.pins if p in graph.pins and graph.pins[p].node in members]
        outside = [p for p in sig.pins if p in graph.pins and graph.pins[p].node not in members]
        if not inside or not (outside or name in watched):
            continue
        writers = [p for p in inside if graph.pins[p].dir in ("out", "io")]
        kind = sig.type or graph.pins[inside[0]].type
        if writers:
            outputs.append(("s:" + name, name, kind, writers[0]))
        else:
            inputs.append(("s:" + name, name, kind, inside[0]))
        done.update(inside)
    for full in extra:
        pin = graph.pins.get(full)
        if pin is None or pin.node not in members or full in done:
            continue
        port = ("p:" + full, full, pin.type, full)
        (outputs if pin.dir == "out" else inputs).append(port)
    rank = {k: i for i, k in enumerate(order)}
    key = lambda port: (rank.get(port[0], len(rank)), natural_key(port[1]))
    return sorted(inputs, key=key), sorted(outputs, key=key)

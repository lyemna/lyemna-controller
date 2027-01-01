# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""HAL files as nodes and wires, for the HAL node page (no Qt).

A HalDocument holds the text of one or more HAL files: the machine's
own (every [HAL] HALFILE and POSTGUI_HALFILE of an ini, in load order)
or a single file opened on its own. build_graph() reads that text into
a HalGraph: a node per component instance (and2.0, joint.0, halui.machine,
the EtherCAT terminal lcec.0.3...), its pins, and a signal per `net`,
drawn as wires from the pin that writes it to the pins that read it.

Edits are made to the text, never to a separate model: connect() adds a
`net` line, disconnect() takes a pin out of its `net` line, set_value()
writes a `setp`, add_component() a `loadrt` / `addf`. The graph is read
again after each one, so what the page shows is always what HAL will
read, comments and the order of the files kept. Nothing here talks to
the running HAL: a saved file takes effect at the next LinuxCNC start.

Input and Output nodes are signals of their own: an Input is a signal
with a value (`newsig` + `sets`) to feed pins; an Output a named signal
(`newsig`) whose live value the node shows, listed in the layout file
(hal_nodes.json, see load_layout) as the HAL text can't tell them apart.
"""

import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import hal_catalog as cat
from . import hal_hints
from . import esp32_io_protocol
from .hal_lcec import lcec_pins
# The generic graph (nodes, pins, wires, cards, layout, containers): shared
# with any node graph (node_graph.py); imported here under the names the
# HAL page and its tests have always used.
from .node_graph import (  # noqa: F401
    GROUP_COLORS,
    MAX_REROUTES,
    MAX_INSTANCES,
    Pin,
    Node,
    Signal,
    Problem,
    Graph,
    natural_key,
    SPLIT_IN,
    SPLIT_OUT,
    INSTANCE_SEP,
    instance_card,
    instance_number,
    card_node,
    pin_card,
    cards,
    instance_counts,
    plan_instances,
    backward_wires,
    self_wired,
    auto_split,
    auto_layout,
    layered_layout,
    CONTAINER_PREFIX,
    PORTS_IN,
    PORTS_OUT,
    MAX_CONTAINERS,
    container_card,
    container_index,
    container_ports,
    SIG_PREFIX,
    MAX_MONITORS,
    LAMP_COLORS,
)
from .node_graph import group_layout as _group_layout

HAL_TYPES = ("bit", "float", "s32", "u32", "s64", "u64", "port")
NODE_TYPES = ("bit", "float", "s32", "u32")   # Input / Output nodes
ARROWS = {"=>": "out", "<=": "in", "<=>": "io"}
EDIT_MARK = "# --- added on the HAL node page ---"
MAX_FILE_BYTES = 1_000_000
MAX_FILES = 32

MAX_EXTRA_PINS = 600         # pins added to the graph from the HAL tree
MAX_WATCH = 200              # rows of the HAL tree's Watch list
# Drag and drop from the HAL tree to the node canvas: a JSON list of pins.
PINS_MIME = "application/x-lyemna-hal-pins"
MAX_DROP_BYTES = 65536


NODE_MIME = "application/x-lyemna-hal-node"     # a node dragged from the Graph tab's library


def encode_dropped_node(kind, what):
    return json.dumps([kind, what]).encode("utf-8")


def decode_dropped_node(data):
    """(kind, what) of a node dragged from the library: ("comp", a catalog
    component), ("input" / "output", a node type) or ("halui", a UI
    button's pin, hal_hints.UI_PINS); None for anything else (the drop is
    checked as any input)."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > 256:
        return None
    try:
        value = json.loads(bytes(data).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not (isinstance(value, list) and len(value) == 2 and all(isinstance(v, str) for v in value)):
        return None
    kind, what = value
    if kind == "comp" and what in cat.COMPONENTS:
        return kind, what
    if kind in ("input", "output") and what in NODE_TYPES:
        return kind, what
    if kind == "halui" and what in hal_hints.UI_PINS:
        return kind, what
    return None


def decode_dropped_pins(data):
    """The pin names in dropped bytes, checked (a list of HAL names,
    MAX_EXTRA_PINS at most), or [] for anything else."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_DROP_BYTES:
        return []
    try:
        names = json.loads(bytes(data).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    if not isinstance(names, list):
        return []
    return [n for n in names[:MAX_EXTRA_PINS] if isinstance(n, str) and valid_name(n)]

# HAL names: the sim's signals have colons (J0:pos-fb).
_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:+\-]{0,99}$")
_INI_REF = re.compile(r"\[([A-Za-z0-9_]+)\]([A-Za-z0-9_]+)")
_FILE_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,99}\.hal$")


class HalEditError(ValueError):
    """An edit HAL would refuse (two writers, mismatched types...), with
    the reason for the operator."""


def valid_name(name):
    return isinstance(name, str) and bool(_NAME.match(name))


def valid_watch(key):
    """A Watch list entry: "<section>:<name>"."""
    if not isinstance(key, str):
        return False
    section, _sep, name = key.partition(":")
    return section in ("Pins", "Signals", "Parameters") and valid_name(name)


_INI_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,80}\.ini$")


def machine_inis(folder):
    """The ini files in `folder` that name HAL files (machine configs),
    sorted."""
    found = []
    for path in sorted(Path(folder).glob("*.ini")):
        if not _INI_NAME.match(path.name):
            continue
        try:
            if path.stat().st_size < 1_000_000 and "HALFILE" in path.read_text(encoding="utf-8", errors="replace"):
                found.append(path)
        except OSError:
            continue
    return found


def ini_for_file(folder, file_name):
    """The machine ini in `folder` whose [HAL] section loads `file_name`
    (HALFILE / POSTGUI_HALFILE), or None."""
    for path in machine_inis(folder):
        values = [v for k, v in read_ini(path).get("HAL", []) if k in ("HALFILE", "POSTGUI_HALFILE")]
        if file_name in values:
            return path
    return None


def valid_file_name(name):
    return isinstance(name, str) and bool(_FILE_NAME.match(name))


def check_value(kind, text):
    """`text` as HAL writes it for a pin or signal of `kind`; raises
    HalEditError when it isn't one."""
    text = str(text).strip()
    if kind == "bit":
        upper = text.upper()
        if upper in ("1", "TRUE"):
            return "1"
        if upper in ("0", "FALSE"):
            return "0"
        raise HalEditError("A bit is 0 or 1.")
    try:
        if kind in ("s32", "u32", "s64", "u64"):
            number = int(text, 0)
            bits = 32 if kind.endswith("32") else 64
            low, high = (0, 2 ** bits - 1) if kind.startswith("u") else (-2 ** (bits - 1), 2 ** (bits - 1) - 1)
            if not low <= number <= high:
                raise HalEditError(f"A {kind} is {low} to {high}.")
            return str(number)
        number = float(text)
    except ValueError:
        raise HalEditError(f"Not a number: {text}") from None
    if not math.isfinite(number):
        raise HalEditError("Not a finite number.")
    return repr(number) if number != int(number) else str(int(number)) if abs(number) < 1e15 else repr(number)


# -- files ------------------------------------------------------------------

def read_ini(path):
    """{section: [(key, value), ...]} of an ini (keys may repeat, as
    LinuxCNC's do: HALFILE)."""
    sections, current = {}, None
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and line.endswith("]"):
            current = sections.setdefault(line[1:-1].strip(), [])
        elif current is not None and "=" in line:
            key, value = line.split("=", 1)
            current.append((key.strip(), value.strip()))
    return sections


def ini_value(ini, section, key):
    for k, v in ini.get(section, ()):
        if k == key:
            return v
    return None


def twopass_on(ini):
    """True when the ini's [HAL] TWOPASS is set. LinuxCNC's twopass.tcl
    takes any non-empty value (VERBOSE / NODELETE are options, not an
    off switch): every file's loadrt lines are loaded first, merged per
    component, then the rest of the files run."""
    return bool((ini_value(ini or {}, "HAL", "TWOPASS") or "").strip())


@dataclass
class HalFile:
    path: str            # absolute, or "" for a file that wasn't read
    label: str           # as the ini names it
    kind: str            # "halfile", "postgui" or "file" (opened on its own)
    lines: list = field(default_factory=list)
    note: str = ""       # why it wasn't read ("" when it was)

    @property
    def readable(self):
        return not self.note


def _read_hal(path, label, kind):
    path = Path(path)
    try:
        if not path.is_file():
            return HalFile("", label, kind, note="not found")
        if path.stat().st_size > MAX_FILE_BYTES:
            return HalFile("", label, kind, note="too big")
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return HalFile("", label, kind, note=f"can't read ({exc.strerror or exc})")
    return HalFile(str(path.resolve()), label, kind, text.splitlines())


def machine_files(ini_path):
    """The ini's HAL files in load order. Tcl files and LinuxCNC's own
    library files (LIB:) are listed, not read."""
    ini_path = Path(ini_path)
    ini = read_ini(ini_path)
    files = []
    for key, kind in (("HALFILE", "halfile"), ("POSTGUI_HALFILE", "postgui")):
        for k, value in ini.get("HAL", ()):
            if k != key or len(files) >= MAX_FILES:
                continue
            name = value.split()[0] if value.split() else ""
            if name.startswith("LIB:"):
                files.append(HalFile("", value, kind, note="LinuxCNC library file, not read"))
            elif name.lower().endswith(".tcl"):
                files.append(HalFile("", value, kind, note="Tcl file, not read"))
            elif name:
                path = Path(name)
                files.append(_read_hal(path if path.is_absolute() else ini_path.parent / path, value, kind))
    return files, ini


# -- parsing ----------------------------------------------------------------

@dataclass
class Statement:
    file: int            # index in the document's files
    first: int           # first and last line (a "\" continues a line)
    last: int
    raw: list            # words as written
    words: list          # with [SECTION]KEY replaced from the ini


def statements(lines, file_index=0, ini=None):
    out, i = [], 0
    while i < len(lines):
        first, text = i, lines[i]
        while text.rstrip().endswith("\\") and i + 1 < len(lines):
            i += 1
            text = text.rstrip()[:-1] + " " + lines[i]
        raw = []
        for word in text.split():
            if word.startswith("#"):
                break
            raw.append(word)
        if raw:
            words = [_INI_REF.sub(lambda m: ini_value(ini or {}, m.group(1), m.group(2)) or m.group(0), w)
                     for w in raw]
            words = " ".join(words).split()
            out.append(Statement(file_index, first, i, raw, words))
        i += 1
    return out


# -- the graph --------------------------------------------------------------


@dataclass
class HalGraph(Graph):
    # comp -> the loadrt Statement an edit changes: the first, or with
    # TWOPASS the last (a new count= instance is numbered after all the
    # others, so growing the last line renumbers none of them).
    loadrt: dict = field(default_factory=dict)
    loadrt_lines: dict = field(default_factory=dict)  # comp -> [Statement, ...] in load order
    load_of: dict = field(default_factory=dict)       # instance -> the loadrt Statement making it
    twopass: bool = False                              # the ini's [HAL] TWOPASS
    instances: dict = field(default_factory=dict)  # instance -> comp
    threads: dict = field(default_factory=dict)    # thread -> [function, ...] (addf order)
    # Pins known to exist though the files may not use them: every pin of
    # the EtherCAT terminals in the lcec_conf file -> (type, dir).
    declared: dict = field(default_factory=dict)
    # A file loaded after the machine's: pins of its nodes the machine's
    # files net, shown on those signals but not netted in this file.
    machine_pins: set = field(default_factory=set)


def node_of(pin, instances):
    """The node a pin belongs to: the longest loaded instance it starts
    with, else a guess from its name (joint.0.motor-pos-cmd -> joint.0)."""
    best = ""
    for inst in instances:
        if pin.startswith(inst + ".") and len(inst) > len(best):
            best = inst
    if best:
        return best
    parts = pin.split(".")
    if len(parts) < 2:
        return pin
    if parts[0] == "lcec" and len(parts) >= 4:
        return ".".join(parts[:3])
    if parts[0] == "halui" and len(parts) >= 3:
        if len(parts) >= 4 and (parts[2].isdigit() or len(parts[2]) == 1):
            return ".".join(parts[:3])
        return ".".join(parts[:2])
    if len(parts) >= 3 and (parts[1].isdigit() or (parts[0] == "axis" and len(parts[1]) == 1)):
        return ".".join(parts[:2])
    return parts[0]


# Components written before count= (older C ones) take num_chan= for how
# many they make; HAL refuses count= on them ("Unknown parameter").
_COUNT_WORDS = {"siggen": "num_chan"}


def count_word(comp):
    """The loadrt word that says how many of `comp` to make."""
    return _COUNT_WORDS.get(comp, "count")


def _load_instances(words):
    """loadrt words -> (comp, instance names or None, how: "count",
    "names" or ""). num_chan= counts as count= (see _COUNT_WORDS)."""
    comp = words[1] if len(words) > 1 else ""
    for word in words[2:]:
        key, sep, number = word.partition("=")
        if sep and key in ("count", "num_chan"):
            try:
                count = max(0, min(int(number), 1000))
            except ValueError:
                count = 0
            return comp, [f"{comp}.{i}" for i in range(count)], "count"
        if word.startswith("names="):
            return comp, [n for n in word[6:].split(",") if n], "names"
    if comp in cat.COMPONENTS:
        return comp, [f"{comp}.0"], ""
    return comp, None, ""


def build_graph(files, ini=None, outputs=(), live=None, extra=(), context=None, join_context=False):
    """The graph of `files` (HalFile list, load order). `outputs`: signal
    names shown as Output nodes. `live`: {"pins": {name: (type, dir,
    value, signal)}, "signals": {name: value}} from the running HAL.
    `extra`: pins to show though nothing connects them (added from the HAL
    tree to be wired). `context`: the machine's HAL around a file opened
    on its own (machine_context): its pins are known (types, the tree's
    All list) and a second net on one of its netted pins is an error.
    `join_context`: the file is loaded after the machine's (an add-on):
    the machine's signals on its nodes' pins show (g.machine_pins)."""
    g = HalGraph()
    g.twopass = twopass_on(ini)
    if context:
        g.declared.update(context["pins"])
    # Where each instance is loaded and each pin / function first used
    # ((file, line), load order): without TWOPASS, LinuxCNC runs the
    # files line by line, so a use above its loadrt fails.
    load_at, use_at = {}, {}
    counted = {}                        # comp -> count= instances so far (TWOPASS numbering)

    def where(st):
        return f"{files[st.file].label}:{st.first + 1}"

    def used(name, st):
        use_at.setdefault(name, ((st.file, st.first), st))
    live_pins = (live or {}).get("pins", {})
    live_sigs = (live or {}).get("signals", {})
    sig_pins, pin_sig, pin_arrow = {}, {}, {}
    setp, sets, newsig, threads, sig_file = {}, {}, {}, {}, {}
    # Pins these files take off a signal: an add-on that unlinkp's a pin
    # the machine nets (to put a gate in front of it) may net it again.
    unlinked = set()
    first_seen = {}
    order = []

    def see(pin, index):
        first_seen.setdefault(pin, index)
        if pin not in order:
            order.append(pin)

    def link(sig, pin, arrow, index):
        old = pin_sig.get(pin)
        if old is not None and old != sig:
            g.problems.append(Problem("error", f"{pin} is on two signals: {old} and {sig}", "pin", pin))
            return
        if old is None:
            sig_pins.setdefault(sig, []).append(pin)
            pin_sig[pin] = sig
        if arrow:
            pin_arrow[pin] = arrow
        see(pin, index)

    for index, hal_file in enumerate(files):
        if not hal_file.readable:
            continue
        for st in statements(hal_file.lines, index, ini):
            w, cmd = st.words, st.words[0]
            if cmd == "loadrt" and len(w) > 1:
                comp, names, how = _load_instances(w)
                earlier = g.loadrt_lines.setdefault(comp, [])
                # TWOPASS covers the HALFILEs only: POSTGUI_HALFILEs run
                # line by line after the screen starts.
                merged = g.twopass and hal_file.kind != "postgui"
                if earlier and not merged:
                    g.problems.append(Problem(
                        "error", f"{comp} is loaded twice ({where(earlier[0])} and {where(st)}): LinuxCNC "
                                 "refuses a second loadrt of a component unless the ini's [HAL] TWOPASS is on.",
                        "node", (names or [comp])[0]))
                elif earlier:
                    # twopass.tcl: count= lines are summed (numbered on
                    # after the earlier ones), names= joined, a bare loadrt
                    # loads it once; count= and names= can't be mixed.
                    forms = {_load_instances(s.words)[2] for s in earlier} - {""}
                    if how and forms and how not in forms:
                        g.problems.append(Problem(
                            "error", f"{comp}: TWOPASS can't mix count= and names= ({where(earlier[0])} and "
                                     f"{where(st)}); LinuxCNC stops at this line.", "node", (names or [comp])[0]))
                        names = []
                    elif how == "count":
                        start = counted.get(comp, 0)
                        names = [f"{comp}.{i}" for i in range(start, start + len(names))]
                    elif how == "":
                        names = []
                if how == "count":
                    counted[comp] = counted.get(comp, 0) + len(names or ())
                earlier.append(st)
                if merged or comp not in g.loadrt:
                    g.loadrt[comp] = st
                for name in names or ():
                    g.instances[name] = comp
                    g.load_of.setdefault(name, st)
                    load_at.setdefault(name, (st.file, st.first))
            elif cmd == "loadusr" and "lcec_conf" in w:
                args = [a for a in w[w.index("lcec_conf") + 1:] if not a.startswith("-")]
                if args and hal_file.path:
                    conf = Path(args[-1])
                    conf = conf if conf.is_absolute() else Path(hal_file.path).parent / conf
                    try:
                        g.declared.update(lcec_pins(conf))
                    except ValueError as exc:
                        g.problems.append(Problem("warning", f"EtherCAT configuration: {exc}"))
            elif cmd == "loadusr" and any(a.endswith("esp32_io.py") for a in w):
                # ESP32 test I/O: all its pins, as the EtherCAT terminals'.
                try:
                    g.declared.update(esp32_io_protocol.loadusr_pins(w))
                except ValueError as exc:
                    g.problems.append(Problem("warning", f"ESP32 test I/O: {exc}"))
            elif cmd == "addf" and len(w) > 2:
                used(w[1], st)
                threads.setdefault(w[1], w[2])
                g.threads.setdefault(w[2], []).append(w[1])
            elif cmd == "net" and len(w) > 1:
                sig = w[1]
                sig_pins.setdefault(sig, [])
                sig_file.setdefault(sig, index)
                # "a => b c": a writes, b and c read; "a <= b": b writes;
                # "<=>": both ways. With no arrow the direction stays open.
                pending, dirs, after = [], {}, None
                for word in w[2:]:
                    if word in ARROWS:
                        if after is None:
                            for p in pending:
                                dirs[p] = {"=>": "out", "<=": "in", "<=>": "io"}[word]
                        after = {"=>": "in", "<=": "out", "<=>": "io"}[word]
                        continue
                    pending.append(word)
                    if after:
                        dirs[word] = after
                for p in pending:
                    used(p, st)
                    link(sig, p, dirs.get(p), index)
            elif cmd in ("linkps", "linksp") and len(w) > 2:
                pin, sig = (w[1], w[2]) if cmd == "linkps" else (w[2], w[1])
                sig_pins.setdefault(sig, [])
                used(pin, st)
                link(sig, pin, None, index)
            elif cmd == "unlinkp" and len(w) > 1:
                unlinked.add(w[1])
                sig = pin_sig.pop(w[1], None)
                if sig is not None:
                    sig_pins[sig].remove(w[1])
            elif cmd == "setp" and len(w) > 2:
                setp[w[1]] = w[2]
                used(w[1], st)
                see(w[1], index)
            elif cmd == "sets" and len(w) > 2:
                sets[w[1]] = w[2]
            elif cmd == "newsig" and len(w) > 2:
                newsig[w[1]] = (w[2] if w[2] in HAL_TYPES else None, index)
                sig_pins.setdefault(w[1], [])

    flagged = set()
    for name, (at, st) in use_at.items():
        inst = node_of(name, g.instances)
        if inst in flagged or inst not in load_at or at >= load_at[inst]:
            continue
        if g.twopass and files[g.load_of[inst].file].kind != "postgui":
            continue                    # loaded in pass 0, before any use
        flagged.add(inst)
        g.problems.append(Problem(
            "error", f"{name} is used at {where(st)}, before {where(g.load_of[inst])} loads {inst}: "
                     "LinuxCNC runs the HAL files line by line and refuses it. Move the loadrt up, "
                     "or set [HAL] TWOPASS = on in the ini.", "node", inst))

    # Pins of a live HAL that are on a signal, for the parts the files
    # here don't show (a Tcl file, LinuxCNC's own library files). Only
    # then: a file opened on its own shows its own nodes, not the whole
    # running machine around them (its signals still get live values).
    fill_in = any(not f.readable for f in files)
    for name, (kind, direction, value, sig) in live_pins.items() if fill_in else ():
        if sig and name not in pin_sig:
            sig_pins.setdefault(sig, []).append(name)
            pin_sig[name] = sig
            order.append(name)

    # Pins added from the HAL tree, to wire them.
    for name in extra:
        if name not in order and valid_name(name):
            order.append(name)

    # An add-on file: its nodes' pins that the machine's files net show on
    # those signals (esp32_io.hal's esp1-out-01 on esp1.out-01), so a wire
    # to one joins that signal (connect) and a Lamp watches it, and the
    # file never nets such a pin again (HAL refuses a second net on a pin).
    if context and join_context:
        present = {node_of(name, g.instances) for name in order} | set(g.instances)
        for name, (sig, _where) in context["netted"].items():
            if name not in pin_sig and name not in unlinked and node_of(name, g.instances) in present:
                sig_pins.setdefault(sig, []).append(name)
                pin_sig[name] = sig
                order.append(name)
                g.machine_pins.add(name)

    # Every pin of a loaded catalog component, connected or not.
    for inst, comp in g.instances.items():
        entry = cat.COMPONENTS.get(comp)
        if entry:
            for short, _k, _d in entry[2]:
                full = f"{inst}.{short}"
                if full not in order:
                    order.append(full)
                    first_seen.setdefault(full, first_seen.get(inst))

    def add_node(name, **kw):
        node = g.nodes.get(name)
        if node is None:
            node = g.nodes[name] = Node(name, **kw)
        return node

    for full in order:
        inst = node_of(full, g.instances)
        comp = g.instances.get(inst)
        node = add_node(inst, comp=comp if comp in cat.COMPONENTS else None, loaded=inst in g.instances)
        if node.file is None:
            node.file = first_seen.get(full)
        short = full[len(inst) + 1:] if full.startswith(inst + ".") else full
        pin = Pin(full, inst, short, value=setp.get(full), signal=pin_sig.get(full))
        known = live_pins.get(full)
        if known:
            pin.type, pin.dir, pin.live, pin.sure = known[0], known[1], known[2], True
        else:
            spec = cat.component_pin(comp, short) if comp else None
            spec = spec or g.declared.get(full) or cat.system_pin(full)
            if spec:
                pin.type, pin.dir, pin.sure = spec[0], spec[1], True
            else:
                pin.dir = pin_arrow.get(full)
        node.pins[short] = pin
        g.pins[full] = pin
    for node in g.nodes.values():
        entry = cat.COMPONENTS.get(node.comp) if node.comp else None
        if entry:
            # The catalog's order (in0, in1, out), not the files' order.
            rank = {short: i for i, (short, _k, _d) in enumerate(entry[2])}
            node.pins = dict(sorted(node.pins.items(), key=lambda kv: rank.get(kv[0], len(rank))))
        else:
            # din-0, din-1 ... din-10, not in the order the files use them.
            node.pins = dict(sorted(node.pins.items(), key=lambda kv: natural_key(kv[0])))
        for funct, thread in threads.items():
            if funct == node.name or funct.startswith(node.name + "."):
                node.thread = thread
                break

    # Input / Output nodes: a signal with a value, or one listed as an output.
    for sig_name in sig_pins:
        # A signal the files declare (newsig) that pins write and none reads
        # is an Output node too, so a file shows it without the page's saved
        # layout (the machine HAL files declare none).
        # A sets'd signal that a pin writes too (esp32_io.hal's esp1-out-01,
        # joined by a toggle's output) is a plain signal: sets only gave it
        # its value until the writer came, and HAL refuses sets after that.
        written = any(g.pins[p].sure and g.pins[p].dir in ("out", "io")
                      for p in sig_pins[sig_name] if p in g.pins)
        kind = "input" if sig_name in sets and not written else "output" if sig_name in outputs or (
            sig_name in newsig and sig_pins[sig_name]
            and all(g.pins[p].dir in ("out", "io") for p in sig_pins[sig_name] if p in g.pins)) else None
        if kind is None:
            continue
        name = SIG_PREFIX + sig_name
        node = add_node(name, kind=kind, file=newsig.get(sig_name, (None, sig_file.get(sig_name)))[1])
        pin = Pin(name, name, "value", type=newsig.get(sig_name, (None,))[0],
                  dir="out" if kind == "input" else "in", sure=True,
                  value=sets.get(sig_name), signal=sig_name)
        node.pins["value"] = pin
        g.pins[name] = pin
        sig_pins[sig_name] = ([name] if kind == "input" else []) + sig_pins[sig_name] + \
            ([name] if kind == "output" else [])

    for sig_name, pins in sig_pins.items():
        decl = newsig.get(sig_name, (None, sig_file.get(sig_name)))
        sig = Signal(sig_name, decl[0], list(pins), sets.get(sig_name), decl[1])
        sig.live_only = all(p in live_pins and first_seen.get(p) is None for p in pins) and bool(pins) \
            and sig_name not in newsig and sig_name not in sig_file and not g.machine_pins.intersection(pins)
        if sig_name in live_sigs:
            sig.value = live_sigs[sig_name]
        g.signals[sig_name] = sig

    _infer(g)
    _check(g, setp, sets)
    if context:
        # A machine signal its files write (esp1-in-03 by the board,
        # pendant-run by the pendant): joined here, it has a writer.
        written = {sig for name, (sig, _f) in context["netted"].items()
                   if (context["pins"].get(name) or (None, None))[1] in ("out", "io")}
        g.problems = [p for p in g.problems
                      if not (p.kind == "signal" and p.target in written and p.text.startswith("Nothing writes"))]
        for name, pin in g.pins.items():
            taken = context["netted"].get(name)
            if name in unlinked:
                continue
            if pin.signal is not None and taken and taken[0] != pin.signal and not name.startswith(SIG_PREFIX):
                g.problems.append(Problem(
                    "error", f"{name} is already in signal {taken[0]} ({taken[1]}): LinuxCNC refuses a "
                             f"second net on a pin. Name this signal {taken[0]} to join it.", "pin", name))
    return g


def _in_setup(lines, statement):
    """True if `statement` lies in a complete file's loaded part."""
    if SETUP_START not in lines:
        return False
    start = lines.index(SETUP_START)
    end = lines.index(SETUP_END, start) if SETUP_END in lines[start:] else start
    return start < statement.first <= end


def machine_context(ini_path):
    """The machine's HAL as seen by a file opened or made on its own:
    {"pins": {pin: (type, dir)} every pin its files use or its EtherCAT
    terminals have, "netted": {pin: (signal, file)}, "loads": {component:
    file}, "label": the machine's main HAL file}. None if the ini can't be
    read."""
    try:
        doc = HalDocument.open_machine(ini_path)
        g = doc.graph()
    except (OSError, HalEditError, ValueError):
        return None
    pins = dict(g.declared)
    for name, pin in g.pins.items():
        if not name.startswith(SIG_PREFIX) and pin.type:
            pins[name] = (pin.type, pin.dir)
    labels = [f.label for f in doc.files]
    netted = {}
    for name, pin in g.pins.items():
        if pin.signal is not None and not name.startswith(SIG_PREFIX):
            sig = g.signals.get(pin.signal)
            where = labels[sig.file] if sig is not None and sig.file is not None and sig.file < len(labels) else ""
            netted[name] = (pin.signal, where or (labels[0] if labels else "the machine files"))
    loads = {}
    for comp, st in g.loadrt.items():
        loads[comp] = labels[st.file] if st.file is not None and st.file < len(labels) else ""
    # The machine's own lines a complete file copies when its nodes need a
    # module (see setup_lines): [(kind, module, [text lines])] in load order.
    setup = []
    for st in doc._statements():
        text = doc.files[st.file].lines[st.first:st.last + 1]
        cmd = st.words[0] if st.words else ""
        if cmd == "loadrt" and len(st.words) > 1:
            module = "kins" if st.raw[1].startswith("[KINS]") else st.words[1]
            setup.append(("load", module, text))
        elif cmd == "loadusr" and "lcec_conf" in st.words:
            setup.append(("load", "lcec", text))
        elif cmd == "loadusr" and any(a.endswith("esp32_io.py") for a in st.words):
            name = esp32_io_protocol.loadusr_name(st.words)
            if name:
                setup.append(("load", name, text))
        elif cmd == "addf" and len(st.words) > 1:
            module = _function_module(st.words[1], g.instances)
            if module:
                setup.append(("addf", module, text))
    return {"pins": pins, "netted": netted, "loads": loads, "label": labels[0] if labels else "",
            "setup": setup, "instances": dict(g.instances)}


_MOTION_NODES = ("motion", "joint", "axis", "spindle")


def _function_module(funct, instances):
    """The loadrt module a thread function belongs to (or None)."""
    first = funct.split(".")[0]
    if funct.startswith("motion-"):
        return "motmod"
    if first == "lcec":
        return "lcec"
    owners = [i for i in instances if funct == i or funct.startswith(i + ".")]
    return instances[max(owners, key=len)] if owners else None


def pin_module(name, instances):
    """The loadrt module that makes HAL pin (or node) `name`, or None
    (LinuxCNC's own iocontrol, halui... that the launcher starts)."""
    first = name.split(".")[0]
    if first in _MOTION_NODES:
        return "motmod"
    if first == "lcec":
        return "lcec"
    if esp32_io_protocol.NAME_RE.match(first):
        return first                    # its esp32_io.py loadusr line (machine_context)
    owners = [i for i in instances if name == i or name.startswith(i + ".")]
    return instances[max(owners, key=len)] if owners else None


SETUP_START = "# --- loaded for the nodes below (kept by the HAL node page) ---"
SETUP_END = "# --- end of the loaded part ---"


def setup_lines(needed, context):
    """A complete file's loaded part: the machine's own lines for the
    modules in `needed` and what they need (a thread function needs
    motmod, which makes servo-thread; motmod needs the kinematics; lcec
    its lcec_conf), loads first then addf, each in the machine's order
    (the thread order: lcec.read-all first, lcec.write-all last)."""
    needed = set(needed)
    setup = (context or {}).get("setup", [])
    if any(kind == "addf" and module in needed for kind, module, _t in setup):
        needed.add("motmod")
    if "motmod" in needed:
        needed.add("kins")
    loads = [line for kind, module, text in setup if kind == "load" and module in needed for line in text]
    addfs = [line for kind, module, text in setup if kind == "addf" and module in needed for line in text]
    if not loads and not addfs:
        return []
    return [SETUP_START, *loads, *([""] if addfs else []), *addfs, SETUP_END, ""]


def _infer(g):
    """Directions and types the catalog and the live HAL leave open.
    halcmd ignores net arrows (EL7_machine.hal even has some backwards),
    so they are only hints: a signal with a known writer makes every open
    pin a reader; one without takes an open pin an arrow calls a writer,
    else its first open pin. A type spreads along the signal."""
    for sig in g.signals.values():
        pins = [g.pins[p] for p in sig.pins]
        open_pins = [p for p in pins if not p.sure]
        has_writer = any(p.sure and p.dir in ("out", "io") for p in pins) or sig.value is not None
        writer = None
        if not has_writer and open_pins:
            writer = next((p for p in open_pins if p.dir == "out"), open_pins[0])
        for p in open_pins:
            p.dir = "out" if p is writer else ("io" if p.dir == "io" else "in")
        kinds = [p.type for p in pins if p.sure and p.type] or ([sig.type] if sig.type else [])
        if kinds and sig.type is None:
            sig.type = kinds[0]
        for p in pins:
            if p.type is None:
                p.type = sig.type
    for pin in g.pins.values():
        if pin.dir is None:
            pin.dir = "in"


def _check(g, setp, sets):
    for sig in g.signals.values():
        pins = [g.pins[p] for p in sig.pins]
        writers = [p for p in pins if p.dir == "out"]
        if len(writers) > 1:
            g.problems.append(Problem("error", f"Signal {sig.name} has {len(writers)} writers: "
                                      + ", ".join(p.name for p in writers), "signal", sig.name))
        types = {p.type for p in pins if p.sure and p.type}
        if sig.type:
            types.add(sig.type)
        if len(types) > 1:
            g.problems.append(Problem("error", f"Signal {sig.name} joins different types: "
                                      + ", ".join(sorted(types)), "signal", sig.name))
        # A machine signal (an add-on's view): its writer or value is in
        # the machine's files.
        if pins and not writers and not any(p.dir == "io" for p in pins) and sig.name not in sets \
                and not g.machine_pins.intersection(sig.pins):
            g.problems.append(Problem("warning", f"Nothing writes signal {sig.name}", "signal", sig.name))
    for name in setp:
        pin = g.pins.get(name)
        if pin is not None and pin.signal is not None and not pin.node.startswith(SIG_PREFIX):
            g.problems.append(Problem("error", f"setp on {name}, which signal {pin.signal} drives",
                                      "pin", name))
    for node in g.nodes.values():
        if node.loaded and node.comp and node.thread is None:
            g.problems.append(Problem("warning", f"{node.name} never runs: no addf to a thread",
                                      "node", node.name))


# -- layout ------------------------------------------------------------------

# Families for Arrange in groups: (key, group title), first match wins.
_FAMILIES = (
    (lambda n: n.kind != "comp", "signals", "Inputs and outputs"),
    (lambda n: n.name.startswith("lcec."), "ethercat", "EtherCAT I/O"),
    (lambda n: n.name.startswith("cia402."), "drives", "Drives (CiA 402)"),
    (lambda n: n.name.split(".")[0] in ("joint", "axis", "motion", "spindle", "iocontrol"),
     "motion", "Motion, joints and spindle"),
    (lambda n: n.name.split(".")[0] == "halui", "halui", "HAL UI (buttons and states)"),
    (lambda n: n.name.split(".")[0] in ("pendant",), "pendant", "MPG pendant"),
    (lambda n: re.match(r"esp\d{1,2}$", n.name.split(".")[0]) is not None, "esp32", "ESP32 test I/O"),
    (lambda n: n.name.split(".")[0] in ("lyemna-ui",), "ui", "Lyemna screen"),
    (lambda n: n.comp in ("timedelay", "oneshot", "edge", "toggle", "flipflop"), "timing", "Timing"),
    (lambda n: n.comp is not None and cat.COMPONENTS[n.comp][0] in ("Math", "Compare", "Convert", "Generator"),
     "math", "Math and conversion"),
    (lambda n: n.comp is not None or n.loaded, "logic", "Logic"),
)


def node_family(node):
    """(key, title) of the group Arrange in groups puts `node` in."""
    for test, key, title in _FAMILIES:
        if test(node):
            return key, title
    first = node.name.split(".")[0]
    return first, first




def group_layout(graph, sizes, pad=24.0, title_h=34.0, gap=70.0, max_height=1900.0, split=(),
                 instances=False):
    """node_graph.group_layout with HAL's families (node_family)."""
    return _group_layout(graph, sizes, pad=pad, title_h=title_h, gap=gap, max_height=max_height, split=split,
                         instances=instances, family_of=node_family)


MAX_PINS_PER_NODE = 400
_LAYOUT_LIMITS = {"positions": 2000, "outputs": 500, "notes": 200, "groups": 200, "reroutes": 1000}
# Monitor nodes (layout "monitors"): {x, y, signal}, a live value card on a
# signal; only a drawing, HAL is unchanged. With "lamp": one of
# LAMP_COLORS, it is drawn as a light of that colour, lit while the signal
# is on (not 0): a Lamp node, to see a bit at a glance.


def _num(v, low=-1e6, high=1e6):
    return isinstance(v, (int, float)) and math.isfinite(v) and low <= v <= high


def clean_layout(data):
    """The layout from hal_nodes.json with anything odd dropped: node
    positions, Output node signals, notes and groups."""
    out = {"positions": {}, "outputs": [], "notes": [], "groups": [], "reroutes": {},
           "extra_pins": [], "watch": [], "tree_all": False, "pin_order": {}, "split": [],
           "auto_split": False, "machine_ini": "", "instances": {}, "auto_instances": False,
           "hidden_pins": {}, "containers": [], "monitors": [], "whole": []}
    if not isinstance(data, dict):
        return out
    # The machine (ini next to this one) a file on its own was made for.
    ini = data.get("machine_ini")
    if isinstance(ini, str) and _INI_NAME.match(ini):
        out["machine_ini"] = ini
    out["tree_all"] = data.get("tree_all") is True
    out["auto_split"] = data.get("auto_split") is True
    out["auto_instances"] = data.get("auto_instances") is True
    # {node: count}: the node's instances (more cards of it, see INSTANCE_SEP).
    instances = data.get("instances", {})
    if isinstance(instances, dict):
        for node, count in list(instances.items())[:_LAYOUT_LIMITS["positions"]]:
            if valid_name(node) and isinstance(count, int) and not isinstance(count, bool) \
                    and 1 <= count <= MAX_INSTANCES:
                out["instances"][node] = count
    # Nodes drawn as two cards, inputs and outputs (see SPLIT_IN).
    for name in (data.get("split") or [])[:_LAYOUT_LIMITS["positions"]]:
        if valid_name(name) and name not in out["split"]:
            out["split"].append(name)
    # Nodes wired to themselves the user joined again (they split by
    # themselves otherwise, see node_graph.self_wired).
    for name in (data.get("whole") or [])[:_LAYOUT_LIMITS["positions"]]:
        if valid_name(name) and name not in out["whole"]:
            out["whole"].append(name)
    # {node: [pin short name, ...]}: the order the user gave a node's pins.
    # {node: [pin short name, ...]}: pins the user hid (drawn again once wired).
    hidden = data.get("hidden_pins", {})
    if isinstance(hidden, dict):
        for node, shorts in list(hidden.items())[:_LAYOUT_LIMITS["positions"]]:
            if valid_name(node) and isinstance(shorts, list):
                kept = list(dict.fromkeys(s for s in shorts[:MAX_PINS_PER_NODE] if valid_name(s)))
                if kept:
                    out["hidden_pins"][node] = kept
    pin_order = data.get("pin_order", {})
    if isinstance(pin_order, dict):
        for node, shorts in list(pin_order.items())[:_LAYOUT_LIMITS["positions"]]:
            if valid_name(node) and isinstance(shorts, list):
                kept = list(dict.fromkeys(s for s in shorts[:MAX_PINS_PER_NODE] if valid_name(s)))
                if kept:
                    out["pin_order"][node] = kept
    for key, limit, check in (("extra_pins", MAX_EXTRA_PINS, valid_name), ("watch", MAX_WATCH, valid_watch)):
        for name in (data.get(key) or [])[:limit]:
            if check(name) and name not in out[key]:
                out[key].append(name)
    reroutes = data.get("reroutes", {})
    if isinstance(reroutes, dict):
        for sig, points in list(reroutes.items())[:_LAYOUT_LIMITS["reroutes"]]:
            if valid_name(sig) and isinstance(points, list):
                good = [[float(p[0]), float(p[1])] for p in points[:MAX_REROUTES]
                        if isinstance(p, list) and len(p) == 2 and all(_num(v) for v in p)]
                if good:
                    out["reroutes"][sig] = good
    pos = data.get("positions", {})
    if isinstance(pos, dict):
        for name, xy in list(pos.items())[:_LAYOUT_LIMITS["positions"]]:
            if isinstance(name, str) and len(name) <= 120 and isinstance(xy, list) and len(xy) == 2 \
                    and all(_num(v) for v in xy):
                out["positions"][name] = [float(xy[0]), float(xy[1])]
    for name in (data.get("outputs") or [])[:_LAYOUT_LIMITS["outputs"]]:
        if valid_name(name) and name not in out["outputs"]:
            out["outputs"].append(name)
    for key, text_key in (("notes", "text"), ("groups", "title")):
        for item in (data.get(key) or [])[:_LAYOUT_LIMITS[key]]:
            if not isinstance(item, dict):
                continue
            box = [item.get(k) for k in ("x", "y", "w", "h")]
            text = item.get(text_key, "")
            if all(_num(v) for v in box) and box[2] > 0 and box[3] > 0 and isinstance(text, str):
                out[key].append({"x": float(box[0]), "y": float(box[1]), "w": float(box[2]),
                                 "h": float(box[3]), text_key: text[:2000]})
                if key == "groups":
                    color = item.get("color", 0)
                    out[key][-1]["color"] = color if isinstance(color, int) and 0 <= color < GROUP_COLORS else 0
    for item in (data.get("monitors") or [])[:MAX_MONITORS]:
        # signal "": a Monitor not connected yet (a wire dropped on it connects it).
        if isinstance(item, dict) and _num(item.get("x")) and _num(item.get("y"))                 and (item.get("signal") == "" or valid_name(item.get("signal"))):
            out["monitors"].append({"x": float(item["x"]), "y": float(item["y"]), "signal": item["signal"]})
            if item.get("lamp") in LAMP_COLORS:
                out["monitors"][-1]["lamp"] = item["lamp"]
    # Containers: {title, nodes, ports}, see container_ports. A node is in
    # one container at most (the first that names it).
    taken = set()
    for item in (data.get("containers") or [])[:MAX_CONTAINERS]:
        if not isinstance(item, dict) or not isinstance(item.get("title", ""), str):
            continue
        nodes = [n for n in (item.get("nodes") or [])[:_LAYOUT_LIMITS["positions"]]
                 if isinstance(n, str) and valid_node_name(n) and n not in taken]
        taken.update(nodes)
        ports = [p for p in (item.get("ports") or [])[:MAX_EXTRA_PINS] if valid_name(p)]
        if nodes:
            out["containers"].append({"title": item.get("title", "")[:80] or "Container",
                                      "nodes": nodes, "ports": list(dict.fromkeys(ports))})
            # Where its Inputs / Outputs panels were dragged inside it
            # (none: beside its nodes).
            for key in ("in_pos", "out_pos"):
                pos = item.get(key)
                if isinstance(pos, list) and len(pos) == 2 and all(_num(v) for v in pos):
                    out["containers"][-1][key] = [float(pos[0]), float(pos[1])]
            # The ports' order (keys "s:<signal>" / "p:<pin>", Move Up / Down).
            order = [k for k in (item.get("order") or [])[:2 * MAX_EXTRA_PINS]
                     if isinstance(k, str) and k[:2] in ("s:", "p:") and valid_name(k[2:])]
            if order:
                out["containers"][-1]["order"] = list(dict.fromkeys(order))
    return out


def valid_node_name(name):
    return valid_name(name) or (name.startswith(SIG_PREFIX) and valid_name(name[len(SIG_PREFIX):]))





def load_layout(path):
    try:
        if Path(path).stat().st_size > MAX_FILE_BYTES:
            return clean_layout({})
        return clean_layout(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return clean_layout({})


def write_atomic(path, text):
    """Write `text` to `path` through a temporary file in the same folder,
    so a crash leaves the old file or the new one, never half of one."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_layout(path, layout):
    write_atomic(path, json.dumps(clean_layout(layout), indent=1) + "\n")


# -- HAL commands (the HAL tree's command line and Set buttons) -------------

# halcmd commands the HAL tree may run on the running HAL: reading ones,
# and the ones that change pins and signals (they ask first). Not
# loadrt / loadusr / unload / addf / delf / start / stop, which load
# code or stop the threads of a machine that may be moving.
READ_COMMANDS = ("show", "getp", "gets", "ptype", "stype", "list", "status")
WRITE_COMMANDS = ("setp", "sets", "net", "unlinkp", "linkps", "linksp", "linkpp", "newsig", "delsig")
_HAL_WORD = re.compile(r"^[A-Za-z0-9_.:+\-=<>]{1,100}$")


def check_hal_command(text):
    """(words, writes) for a command line typed in the HAL tree, or a
    HalEditError saying why it isn't run. Words are given to halcmd as
    they are, never through a shell."""
    text = str(text).strip()
    if not text:
        raise HalEditError("Type a HAL command, as: show pin motion")
    if len(text) > 400:
        raise HalEditError("Too long.")
    words = text.split()
    if len(words) > 32:
        raise HalEditError("Too many words.")
    verb = words[0].lower()
    if verb not in READ_COMMANDS + WRITE_COMMANDS:
        raise HalEditError(f"{words[0]} can't be run here. Allowed: "
                           + ", ".join(READ_COMMANDS + WRITE_COMMANDS) + ".")
    for word in words:
        if not _HAL_WORD.match(word):
            raise HalEditError(f"Not a HAL word: {word[:40]}")
    return [verb] + words[1:], verb in WRITE_COMMANDS


# -- the HAL tree ---------------------------------------------------------------

BROWSE_SECTIONS = ("Components", "Pins", "Parameters", "Signals", "Functions", "Threads")


def node_pin_choices(graph, node, live=None):
    """[(pin, short, type, dir, used)] every pin node `node` has or can
    have (its catalog pins, the EtherCAT configuration's, the running
    HAL's), for the node's Pins… list, in natural order."""
    if node not in graph.nodes or node.startswith(SIG_PREFIX):
        return []
    out = []
    for name, d in browse_items(graph, live)["Pins"].items():
        pin = graph.pins.get(name)
        if (pin.node if pin is not None else node_of(name, graph.instances)) != node:
            continue
        short = pin.short if pin is not None else name[len(node) + 1:]
        used = pin is not None and (pin.signal is not None or pin.value is not None)
        out.append((name, short, d.get("type") or "?", d.get("dir") or "", used))
    return sorted(out, key=lambda c: natural_key(c[0]))[:MAX_PINS_PER_NODE]


# -- values without LinuxCNC (Output nodes) ----------------------------------

# Inputs whose HAL default isn't 0 / FALSE (from the components' sources).
_SIM_DEFAULTS = {("scale", "gain"): 1.0, ("sum2", "gain0"): 1.0, ("sum2", "gain1"): 1.0,
                 ("limit1", "min"): -1e20, ("limit1", "max"): 1e20, ("near", "scale"): 1.0,
                 ("select8", "enable"): True, ("toggle", "debounce"): 2, ("edge", "in-edge"): True,
                 ("oneshot", "rising"): True, ("oneshot", "retriggerable"): True,
                 ("siggen", "frequency"): 1.0, ("siggen", "amplitude"): 1.0}


def _near(i):
    a, b = i["in1"], i["in2"]
    if abs(a - b) <= i["difference"]:
        return {"out": True}
    if a == 0 or b == 0 or (a > 0) != (b > 0):
        return {"out": False}
    return {"out": max(abs(a), abs(b)) <= min(abs(a), abs(b)) * i["scale"]}


def _f2s(i):
    out = int(i["in"])                               # the C cast: toward zero
    over = not -2 ** 31 <= out < 2 ** 31
    return {"out": max(-2 ** 31, min(2 ** 31 - 1, out)), "out-of-range": over}


# What each catalog component without state computes in one period (as its
# LinuxCNC source); components with state (timers, edges, toggles, filters,
# generators) aren't simulated: their outputs show "?".
_SIM = {
    "and2": lambda i: {"out": i["in0"] and i["in1"]},
    "or2": lambda i: {"out": i["in0"] or i["in1"]},
    "xor2": lambda i: {"out": i["in0"] != i["in1"]},
    "not": lambda i: {"out": not i["in"]},
    "select8": lambda i: {f"out{k}": bool(i["enable"]) and i["sel"] == k for k in range(8)},
    "scale": lambda i: {"out": i["in"] * i["gain"] + i["offset"]},
    "sum2": lambda i: {"out": i["in0"] * i["gain0"] + i["in1"] * i["gain1"] + i["offset"]},
    "mult2": lambda i: {"out": i["in0"] * i["in1"]},
    "abs": lambda i: {"out": abs(i["in"]), "sign": i["in"] < 0, "is-positive": i["in"] > 0,
                      "is-negative": i["in"] < 0},
    "limit1": lambda i: {"out": min(max(i["in"], i["min"]), i["max"])},
    "mux2": lambda i: {"out": i["in1"] if i["sel"] else i["in0"]},
    "mux4": lambda i: {"out": i["in%d" % (int(i["sel0"]) + 2 * int(i["sel1"]))]},
    "comp": lambda i: {"out": i["in1"] > i["in0"], "equal": abs(i["in1"] - i["in0"]) <= i["hyst"] / 2},
    "wcomp": lambda i: {"out": i["min"] < i["in"] < i["max"], "under": i["in"] <= i["min"],
                        "over": i["in"] >= i["max"]},
    "near": _near,
    "conv_float_s32": _f2s,
    "conv_s32_float": lambda i: {"out": float(i["in"])},
    "conv_bit_s32": lambda i: {"out": int(i["in"])},
    "conv_s32_bit": lambda i: {"out": i["in"] != 0, "out-of-range": i["in"] not in (0, 1)},
    "conv_u32_float": lambda i: {"out": float(i["in"])},
}


def _parse(kind, text):
    """A HAL value string as a Python value, None when it isn't one."""
    if text is None:
        return None
    try:
        value = check_value(kind or "float", text)
    except HalEditError:
        return None
    if kind == "bit":
        return value == "1"
    return int(value) if kind in ("s32", "u32", "s64", "u64") else float(value)


def format_value(kind, value):
    """How a card shows a value: 1 / 0 for a bit, 6 digits for a float."""
    if value is None:
        return "?"
    if kind == "bit" or isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    return f"{value:.6g}"


def simulate(graph, passes=64):
    """The values the graph gives without LinuxCNC: {signal: text}. Input
    nodes and sets give signals, setp gives pins; components in _SIM are
    worked out until nothing changes (at most `passes` times, so a loop
    can't hang). Unknown (a stateful component, a pin LinuxCNC or a driver
    writes): "?"."""
    values = {}
    driven = {}
    for name, sig in graph.signals.items():
        writers = [w for w in sig.writers(graph) if not w.startswith(SIG_PREFIX)]
        driven[name] = bool(writers)
        if not writers:
            # Nothing writes it: its sets value, else HAL's 0.
            values[name] = _parse(sig.type, sig.value) if sig.value is not None                 else _parse(sig.type or "float", "0")
        else:
            values[name] = None
    nodes = [n for n in graph.nodes.values() if n.comp in _SIM]
    for _ in range(passes):
        changed = False
        for node in nodes:
            inputs = {}
            for short, kind, direction in cat.COMPONENTS[node.comp][2]:
                if direction != cat.IN:
                    continue
                pin = node.pins.get(short)
                if pin is not None and pin.signal is not None:
                    value = values.get(pin.signal)
                elif pin is not None and pin.value is not None:
                    value = _parse(kind, pin.value)
                else:
                    value = _SIM_DEFAULTS.get((node.comp, short), False if kind == cat.BIT else 0)
                if value is None:
                    break
                inputs[short] = bool(value) if kind == cat.BIT else value
            else:
                try:
                    outputs = _SIM[node.comp](inputs)
                except (ArithmeticError, ValueError, KeyError, TypeError):
                    continue
                for short, value in outputs.items():
                    pin = node.pins.get(short)
                    if pin is not None and pin.signal is not None and values.get(pin.signal) != value:
                        values[pin.signal] = value
                        changed = True
        if not changed:
            break
    return {name: format_value(graph.signals[name].type, value) for name, value in values.items()}


# -- running the graph in time without LinuxCNC (HalSimulator) ----------------

def _sim_toggle(i, st, dt):
    # toggle.comp: `in` held for `debounce` periods flips `out` once; it
    # must drop (as long) before the next flip.
    n = max(1, int(i["debounce"]))
    count = st.get("count", 0)
    if i["in"]:
        count = min(count + 1, n)
        if count >= n and not st.get("latched"):
            st["out"], st["latched"] = not st.get("out", False), True
    else:
        count = max(count - 1, 0)
        if count == 0:
            st["latched"] = False
    st["count"] = count
    return {"out": st.get("out", False)}


def _sim_flipflop(i, st, dt):
    if i["reset"]:
        st["out"] = False
    elif i["set"]:
        st["out"] = True
    elif i["clk"] and not st.get("clk", False):
        st["out"] = bool(i["data"])
    st["clk"] = bool(i["clk"])
    out = st.get("out", False)
    return {"out": out, "out-not": not out}


def _sim_edge(i, st, dt):
    prev = st.get("prev", i["in"])
    rising, falling = i["in"] and not prev, prev and not i["in"]
    trig = (rising or falling) if i["both"] else rising if i["in-edge"] else falling
    left = st.get("left", 0.0)
    if trig:
        left, out = max(float(i["out-width-ns"]), 0.0), True        # at least one period
    else:
        left = max(left - dt * 1e9, 0.0)
        out = left > 0
    st["prev"], st["left"] = bool(i["in"]), left
    return {"out": out, "out-invert": not out, "time-left-ns": int(left)}


def _sim_timedelay(i, st, dt):
    out, elapsed = st.get("out", False), st.get("elapsed", 0.0)
    if bool(i["in"]) != out:
        elapsed += dt
        if elapsed >= (i["delay-on"] if i["in"] else i["delay-off"]):
            out, elapsed = bool(i["in"]), 0.0
    else:
        elapsed = 0.0
    st["out"], st["elapsed"] = out, elapsed
    return {"out": out, "elapsed": elapsed}


def _sim_oneshot(i, st, dt):
    prev = st.get("prev", i["in"])
    left = max(st.get("left", 0.0) - dt, 0.0)
    trig = (i["rising"] and i["in"] and not prev) or (i["falling"] and prev and not i["in"])
    if i["reset"]:
        left = 0.0
    elif trig and (i["retriggerable"] or left <= 0):
        left = max(float(i["width"]), 0.0)
    st["prev"], st["left"] = bool(i["in"]), left
    return {"out": left > 0, "out-not": not left > 0, "time-left": left}


def _sim_lowpass(i, st, dt):
    out = st.get("out", 0.0)
    out += (i["in"] - out) * i["gain"]
    st["out"] = out
    return {"out": out}


def _sim_ddt(i, st, dt):
    prev = st.get("prev", i["in"])
    st["prev"] = i["in"]
    return {"out": (i["in"] - prev) / dt}


def _sim_siggen(i, st, dt):
    phase = 0.0 if i["reset"] else (st.get("phase", 0.0) + dt * i["frequency"]) % 1.0
    st["phase"] = phase
    amp, off = i["amplitude"], i["offset"]
    # As LinuxCNC's siggen (checked in halrun): its ramp runs -1..1 over a
    # period; the sawtooth is the ramp, the triangle 2|ramp| - 1 (from 1
    # down to -1 and back), and square / clock are high in the period's
    # second half (ramp >= 0), low in its first.
    ramp = 2 * phase - 1
    return {"sine": amp * math.sin(2 * math.pi * phase) + off,
            "cosine": amp * math.cos(2 * math.pi * phase) + off,
            "triangle": amp * (2 * abs(ramp) - 1) + off, "sawtooth": amp * ramp + off,
            "square": (amp if ramp >= 0 else -amp) + off, "clock": ramp >= 0}


# Components with state, run once per period by HalSimulator: f(inputs,
# state, period s) -> outputs, `state` kept between periods.
_SIM_STATEFUL = {
    "toggle": _sim_toggle, "flipflop": _sim_flipflop, "edge": _sim_edge, "timedelay": _sim_timedelay,
    "oneshot": _sim_oneshot, "lowpass": _sim_lowpass, "ddt": _sim_ddt, "siggen": _sim_siggen,
}


class HalSimulator:
    """The graph run period by period without LinuxCNC (Windows, a Pi
    without realtime): what the HAL section's Run shows. Signals keep their
    values between periods, as in HAL; each period the components with
    state (_SIM_STATEFUL: toggle, edge, timers, generators...) run once on
    the last values, then the others (_SIM) are worked out until nothing
    changes. Values set while it runs (set_input: an Input node, a pin)
    live here only, never in the files. Anything else (LinuxCNC, drivers)
    is unknown: "?"."""

    MAX_PASSES = 64

    def __init__(self, graph, period=0.05):
        if not 0.001 <= float(period) <= 1.0:
            raise ValueError("period must be 1 ms to 1 s")
        self.period = float(period)
        self.time = 0.0
        self.graph = graph
        self._state = {}            # {node: {...}}
        self._values = {}           # {signal: python value or None}
        self._signal_inputs = {}    # {signal: value} set while running
        self._pin_inputs = {}       # {pin: value} set while running

    def set_graph(self, graph):
        """The graph changed (an edit): keep the state of what is still there."""
        self.graph = graph
        self._state = {n: s for n, s in self._state.items() if n in graph.nodes}
        self._values = {s: v for s, v in self._values.items() if s in graph.signals}
        self._signal_inputs = {s: v for s, v in self._signal_inputs.items() if s in graph.signals}
        self._pin_inputs = {p: v for p, v in self._pin_inputs.items() if p in graph.pins}

    def set_input(self, pin, text):
        """Give `pin` a value for the run only: an Input node's pin sets its
        signal, a component's input pin its own value. ValueError when it
        isn't one that can be set, or the value doesn't fit its type."""
        p = self.graph.pins.get(pin)
        if p is None:
            raise ValueError(f"No pin {pin}.")
        kind = p.type or "float"
        value = _parse(kind, check_value(kind, text))
        if p.node.startswith(SIG_PREFIX):
            if p.signal is None:
                raise ValueError(f"{pin} has no signal.")
            self._signal_inputs[p.signal] = value
        elif p.dir == "out":
            raise ValueError("An output's value comes from its component.")
        elif p.signal is not None:
            raise ValueError(f"Signal {p.signal} drives {pin}.")
        else:
            self._pin_inputs[pin] = value

    def input_value(self, pin):
        """The value set for `pin`'s signal (Input node) or pin in this run, or None."""
        p = self.graph.pins.get(pin)
        if p is None:
            return None
        if p.node.startswith(SIG_PREFIX):
            return self._signal_inputs.get(p.signal)
        return self._pin_inputs.get(pin)

    def _inputs(self, node, values):
        inputs = {}
        for short, kind, direction in cat.COMPONENTS[node.comp][2]:
            if direction != cat.IN:
                continue
            pin = node.pins.get(short)
            if pin is not None and pin.signal is not None:
                value = values.get(pin.signal)
            elif pin is not None and pin.name in self._pin_inputs:
                value = self._pin_inputs[pin.name]
            elif pin is not None and pin.value is not None:
                value = _parse(kind, pin.value)
            else:
                value = _SIM_DEFAULTS.get((node.comp, short), False if kind == cat.BIT else 0)
            if value is None:
                return None
            inputs[short] = bool(value) if kind == cat.BIT else value
        return inputs

    def _write(self, node, outputs, values):
        changed = False
        for short, value in outputs.items():
            pin = node.pins.get(short)
            if pin is not None and pin.signal is not None and values.get(pin.signal) != value:
                values[pin.signal] = value
                changed = True
        return changed

    def step(self):
        """Run one period; {signal: text} after it."""
        graph = self.graph
        values = {}
        for name, sig in graph.signals.items():
            writers = [w for w in sig.writers(graph) if not w.startswith(SIG_PREFIX)]
            if name in self._signal_inputs:
                values[name] = self._signal_inputs[name]
            elif not writers:
                values[name] = _parse(sig.type, sig.value) if sig.value is not None                     else _parse(sig.type or "float", "0")
            else:
                values[name] = self._values.get(name)      # as the last period left it
        for node in graph.nodes.values():
            if node.comp in _SIM_STATEFUL:
                inputs = self._inputs(node, values)
                if inputs is None:
                    continue
                try:
                    outputs = _SIM_STATEFUL[node.comp](inputs, self._state.setdefault(node.name, {}),
                                                       self.period)
                except (ArithmeticError, ValueError, KeyError, TypeError):
                    continue
                self._write(node, outputs, values)
        nodes = [n for n in graph.nodes.values() if n.comp in _SIM]
        for _ in range(self.MAX_PASSES):
            changed = False
            for node in nodes:
                inputs = self._inputs(node, values)
                if inputs is None:
                    continue
                try:
                    changed |= self._write(node, _SIM[node.comp](inputs), values)
                except (ArithmeticError, ValueError, KeyError, TypeError):
                    continue
            if not changed:
                break
        self._values = values
        self.time += self.period
        return {name: format_value(graph.signals[name].type, value) for name, value in values.items()}


# -- the halcmd line an action stands for (tooltips) ---------------------------

def hal_command(graph, action, name, value=None):
    """The halcmd command(s) that do what `action` does to `name` on a
    running HAL, one per line ("" when there is none): shown in the HAL
    section's tooltips when Settings › HAL commands is on, so the page can
    be learned as HAL. The page itself edits the files."""
    pin = graph.pins.get(name)
    if action in ("disconnect", "remove_wire") and pin is not None:
        if pin.node.startswith(SIG_PREFIX):
            return ""
        return f"unlinkp {name}"
    if action == "set_value" and pin is not None:
        shown = value if value is not None else "<value>"
        if pin.node.startswith(SIG_PREFIX):
            return f"sets {pin.signal} {shown}" if pin.signal else ""
        return f"setp {name} {shown}"
    if action == "clear_value" and pin is not None:
        return f"# removes the line: setp {name} {pin.value}" if pin.value is not None else ""
    if action == "remove_signal" and name in graph.signals:
        return "\n".join([f"unlinkp {p}" for p in graph.signals[name].pins
                          if not p.startswith(SIG_PREFIX)] + [f"delsig {name}"])
    if action == "rename_signal" and name in graph.signals:
        pins = [p for p in graph.signals[name].pins if not p.startswith(SIG_PREFIX)]
        return f"delsig {name}\nnet <new name> {' '.join(pins)}".rstrip()
    if action == "monitor" and name in graph.signals:
        return f"gets {name}"
    if action == "remove_node" and name in graph.nodes:
        node = graph.nodes[name]
        if node.kind != "comp":
            sig = name[len(SIG_PREFIX):]
            return f"delsig {sig}"
        lines = [f"unlinkp {p.name}" for p in node.pins.values() if p.signal is not None]
        if node.comp is not None and node.thread:
            lines.append(f"delf {name} {node.thread}")
        return "\n".join(lines)
    if action == "add_component" and name in cat.COMPONENTS:
        return f"loadrt {name} count=1\naddf {name}.0 servo-thread"
    if action == "add_signal_node":
        return f"newsig <name> {value or 'bit'}"
    if action == "connect" and value is not None:
        return f"net <signal> {name} {value}"
    return ""


def _comp_of(graph, node):
    item = graph.nodes.get(node)
    return item.comp if item is not None else None


def browse_items(graph, live=None):
    """What the HAL tree lists, {section: {name: details}}: from the
    running HAL when there is one (`live`, a full snapshot), else from the
    files (no parameters then): the pins they use, every pin of their
    catalog components and of the EtherCAT terminals (graph.declared).
    Details are dicts of short strings (type, dir, value, signal,
    owner...), shown as they are; pins and parameters have "used" (on a
    signal or given a value), for the tree's Used / All switch, and pins
    "node" and "comp" (their node, its component), for the tree's node
    icons."""
    live = live or {}
    out = {section: {} for section in BROWSE_SECTIONS}
    if live.get("comps"):
        for name, (kind, state) in live["comps"].items():
            out["Components"][name] = {"kind": kind, "state": state}
    else:
        for name, node in graph.nodes.items():
            if node.kind == "comp":
                out["Components"][name] = {"kind": node.comp or "LinuxCNC / driver",
                                           "state": "in the files"}
    owners = live.get("owners", {})
    if live.get("pins"):
        for name, (kind, direction, value, signal) in live["pins"].items():
            pin = graph.pins.get(name)
            node = pin.node if pin is not None else node_of(name, graph.instances)
            out["Pins"][name] = {"type": kind, "dir": direction, "value": value,
                                 "signal": signal or "", "owner": owners.get(name, ""),
                                 "used": bool(signal) or (pin is not None and pin.value is not None),
                                 "node": node, "comp": _comp_of(graph, node)}
    else:
        for name, pin in graph.pins.items():
            if not name.startswith(SIG_PREFIX):
                out["Pins"][name] = {"type": pin.type or "?", "dir": pin.dir, "value": pin.value or "",
                                     "signal": pin.signal or "", "owner": pin.node,
                                     "used": pin.signal is not None or pin.value is not None,
                                     "node": pin.node, "comp": _comp_of(graph, pin.node)}
        for name, (kind, direction) in graph.declared.items():
            if name not in out["Pins"]:
                node = node_of(name, graph.instances)
                out["Pins"][name] = {"type": kind, "dir": direction, "value": "", "signal": "",
                                     "owner": node, "used": False, "node": node, "comp": None}
                out["Components"].setdefault(node_of(name, graph.instances),
                                             {"kind": "EtherCAT terminal", "state": "in the configuration"})
    for name, (kind, direction, value) in live.get("params", {}).items():
        out["Parameters"][name] = {"type": kind, "dir": direction, "value": value,
                                   "owner": live.get("param_owners", {}).get(name, ""),
                                   "used": name in graph.pins and graph.pins[name].value is not None}
    for name, sig in graph.signals.items():
        writers = sig.writers(graph)
        out["Signals"][name] = {"type": sig.type or "?", "value": sig.value or "",
                                "writer": ", ".join(writers) or "none",
                                "readers": str(len(sig.pins) - len(writers))}
    for name, value in live.get("signals", {}).items():
        out["Signals"].setdefault(name, {"type": "?", "value": value, "writer": "", "readers": ""})
        out["Signals"][name]["value"] = value
    if live.get("threads"):
        threads = {name: list(functs) for name, (_period, functs) in live["threads"].items()}
        periods = {name: period for name, (period, _f) in live["threads"].items()}
    else:
        threads, periods = graph.threads, {}
    for thread, functs in threads.items():
        out["Threads"][thread] = {"period": str(periods.get(thread, "")), "functions": str(len(functs)),
                                  "children": list(functs)}
        for i, funct in enumerate(functs, 1):
            out["Functions"][funct] = {"thread": thread, "order": str(i)}
    for name, users in live.get("functs", {}).items():
        out["Functions"].setdefault(name, {"thread": "none", "order": ""})["users"] = str(users)
    return out


def pins_under(prefix, names):
    """The pins named `prefix` or starting with `prefix.` (a tree branch)."""
    return [n for n in names if n == prefix or n.startswith(prefix + ".")]


# -- the document ------------------------------------------------------------

class HalDocument:
    """HAL files being edited, with undo. Each edit changes their lines
    and reads the graph again (graph())."""

    def __init__(self, files, ini=None, outputs=(), extra=(), context=None):
        self.files = files
        self.ini = ini or {}
        self.context = context          # machine_context() for a file on its own
        # A complete file (one file, with the loaded part): loads what its
        # nodes need itself, in place of the machine's main HAL file.
        self.complete = len(files) == 1 and SETUP_START in files[0].lines
        self.outputs = list(outputs)
        self.extra = list(extra)        # pins shown from the HAL tree
        self.live = None
        self.ini_path = None            # set by open_machine
        self._saved = [list(f.lines) for f in files]
        self._undo = []
        self._graph = None

    @classmethod
    def open_machine(cls, ini_path, outputs=(), extra=()):
        files, ini = machine_files(ini_path)
        doc = cls(files, ini, outputs, extra)
        doc.ini_path = Path(ini_path)   # a file can be linked to it (plan_link)
        return doc

    @classmethod
    def open_file(cls, path, ini=None, outputs=(), extra=(), context=None):
        f = _read_hal(path, Path(path).name, "file")
        if not f.readable:
            raise HalEditError(f"{Path(path).name}: {f.note}")
        return cls([f], ini, outputs, extra, context)

    @classmethod
    def new_file(cls, path, ini=None, outputs=(), extra=(), context=None, complete=False):
        """A new HAL file at `path`, not written until saved: a short header
        saying how to use it, then what the node page adds. `complete`: it
        loads what its nodes need itself (the machine's own loadrt /
        loadusr / addf lines, kept up to date in its loaded part), to be
        used in place of the machine's main HAL file; else an add-on loaded
        after it. Refused if the file exists (open it instead)."""
        path = Path(path)
        if not valid_file_name(path.name):
            raise HalEditError("A HAL file name is letters, digits, - _ . and ends in .hal")
        if path.exists():
            raise HalEditError(f"{path.name} exists already: open it instead.")
        main = (context or {}).get("label") or "the machine's HAL file"
        if complete:
            lines = [f"# {path.name}: made on the Lyemna HAL node page.",
                     "# A complete HAL file: it loads what its nodes need. To use it, name it",
                     f"# in the ini's [HAL] section in place of {main}:",
                     f"#   HALFILE = {path.name}",
                     "", SETUP_START, SETUP_END, ""]
        else:
            lines = [f"# {path.name}: made on the Lyemna HAL node page.",
                     "# To use it, name it in the ini's [HAL] section after " + main + ":",
                     f"#   HALFILE = {path.name}",
                     "# (or POSTGUI_HALFILE when it uses halui or screen pins).",
                     ""]
        doc = cls([HalFile(str(path), path.name, "file", lines)], ini, outputs, extra, context)
        doc._saved = [[]]               # nothing on disk yet: unsaved until Save
        doc._sync_setup()
        return doc

    def _sync_setup(self):
        """A complete file: rewrite its loaded part for what its nodes use
        now (pins on a signal or given a value, and its own thread
        functions), from the machine's lines."""
        if not self.complete or not self.context:
            return
        f = self.files[0]
        if SETUP_START not in f.lines:
            return
        start = f.lines.index(SETUP_START)
        end = f.lines.index(SETUP_END, start) if SETUP_END in f.lines[start:] else start
        stop = end + 1
        if stop < len(f.lines) and not f.lines[stop].strip():
            stop += 1                   # the blank line after the part
        self._graph = None
        g = self._graph_without(start, stop)
        instances = self.context.get("instances", {})
        own = set(g.loadrt)             # modules this file loads itself, below the part
        needed = set()
        for name, pin in g.pins.items():
            if name.startswith(SIG_PREFIX) or (pin.signal is None and pin.value is None):
                continue
            module = pin_module(name, instances)
            if module and module not in own:
                needed.add(module)
        if g.threads:
            needed.add("motmod")        # a thread function needs servo-thread
        part = setup_lines(needed, self.context) or [SETUP_START, SETUP_END, ""]
        f.lines[start:stop] = part
        self._graph = None

    def _graph_without(self, start, stop):
        """The graph with lines start..stop of the file left out."""
        f = self.files[0]
        kept = HalFile(f.path, f.label, f.kind, f.lines[:start] + f.lines[stop:], f.note)
        return build_graph([kept], self.ini, self.outputs, None, self.extra, None)

    # -- reading
    def graph(self):
        if self._graph is None:
            context = self.context
            if context and self.complete:
                # In place of the machine's main file: its nets aren't there.
                context = dict(context, netted={})
            self._graph = build_graph(self.files, self.ini, self.outputs, self.live, self.extra, context,
                                      join_context=not self.complete)
            if self.complete:
                enable = self._graph.pins.get("iocontrol.0.emc-enable-in")
                if enable is None or (enable.signal is None and enable.value is None):
                    # A complete file must close the E-stop chain itself.
                    self._graph.problems.append(Problem(
                        "warning", "Nothing drives iocontrol.0.emc-enable-in: LinuxCNC stays in E-stop. "
                                   "Wire your E-stop chain to it (or setp it to 1 on a bench).",
                        "pin", "iocontrol.0.emc-enable-in"))
        return self._graph

    def set_live(self, live):
        self.live = live
        self._graph = None

    def show_pins(self, names):
        """Show these pins on the graph though nothing connects them (from
        the HAL tree). Returns how many were new."""
        new = [n for n in dict.fromkeys(names) if valid_name(n) and n not in self.extra]
        room = MAX_EXTRA_PINS - len(self.extra)
        self.extra += new[:max(0, room)]
        self._graph = None
        return min(len(new), max(0, room))

    def hide_pins(self, names):
        self.extra = [n for n in self.extra if n not in set(names)]
        self._graph = None

    def changed_files(self):
        return [i for i, f in enumerate(self.files) if f.readable and f.lines != self._saved[i]]

    def can_undo(self):
        return bool(self._undo)

    def undo(self):
        if self._undo:
            lines, outputs = self._undo.pop()
            for f, saved in zip(self.files, lines):
                f.lines = saved
            self.outputs = outputs
            self._graph = None

    def undo_depth(self):
        return len(self._undo)

    def merge_undo(self, depth=None):
        """The edits since undo_depth() was `depth` undo as one (several
        nodes removed at once); without `depth`, the last two (a node added
        with its wire, from a wire dropped on empty graph)."""
        if depth is None:
            depth = len(self._undo) - 2
        del self._undo[max(0, depth) + 1:]

    def revert(self):
        self._remember()
        for f, saved in zip(self.files, self._saved):
            f.lines = list(saved)
        self._graph = None

    def text(self, index):
        return "\n".join(self.files[index].lines) + "\n"

    def saved_lines(self, index):
        """File `index`'s lines as last read or saved (a copy)."""
        return list(self._saved[index])

    # -- saving
    def save(self, index, path=None, backup=True):
        """Write file `index` (to `path`, or over itself, its old text kept
        as <name>.bak). Returns the path written."""
        f = self.files[index]
        target = Path(path or f.path)
        if not valid_file_name(target.name):
            raise HalEditError("A HAL file name is letters, digits, - _ . and ends in .hal")
        if backup and target.exists():
            write_atomic(target.with_name(target.name + ".bak"), target.read_text(encoding="utf-8", errors="replace"))
        write_atomic(target, self.text(index))
        if path is None or Path(path).resolve() == Path(f.path).resolve():
            self._saved[index] = list(f.lines)
        return str(target)

    # -- edits
    def _remember(self):
        self._undo.append(([list(f.lines) for f in self.files], list(self.outputs)))
        del self._undo[:-100]

    def _edited(self):
        self._graph = None
        self._sync_setup()

    def _statements(self):
        for index, f in enumerate(self.files):
            if f.readable:
                yield from statements(f.lines, index, self.ini)

    def _writable(self):
        files = [i for i, f in enumerate(self.files) if f.readable]
        if not files:
            raise HalEditError("No HAL file here can be edited.")
        return files

    def _home(self, *nodes):
        """The file to add a line about these nodes to: the latest one any
        of them first appears in (all of them exist by then), else the
        last file."""
        g, files = self.graph(), self._writable()
        found = [g.nodes[n].file for n in nodes if n in g.nodes and g.nodes[n].file is not None]
        found = [i for i in found if i in files]
        return max(found) if found else files[-1]

    def _append(self, index, lines):
        f = self.files[index]
        if EDIT_MARK not in f.lines:
            if f.lines and f.lines[-1].strip():
                f.lines.append("")
            f.lines.append(EDIT_MARK)
        f.lines.extend(lines)

    def _rewrite(self, st, words):
        """Statement `st` as `words` on one line (keeping its indent), or
        commented out when `words` is None."""
        f = self.files[st.file]
        if words is None:
            new = ["# " + line for line in f.lines[st.first:st.last + 1]]
        else:
            indent = f.lines[st.first][:len(f.lines[st.first]) - len(f.lines[st.first].lstrip())]
            new = [indent + " ".join(words)]
        f.lines[st.first:st.last + 1] = new

    def _drop_pin(self, pin):
        """Take `pin` out of every net, link and setp line (last first, so
        line numbers stay right)."""
        hits = [st for st in self._statements()
                if st.raw[0] in ("net", "linkps", "linksp", "setp") and pin in st.raw[1:]]
        for st in reversed(hits):
            if st.raw[0] == "net" and st.raw[1] != pin:
                words = [w for w in st.raw if w != pin]
                cleaned = words[:2]
                for w in words[2:]:
                    if w in ARROWS and (not cleaned[2:] or cleaned[-1] in ARROWS):
                        continue
                    cleaned.append(w)
                while len(cleaned) > 2 and cleaned[-1] in ARROWS:
                    cleaned.pop()
                self._rewrite(st, cleaned if len(cleaned) > 2 else None)
            else:
                self._rewrite(st, None)

    def connect(self, a, b):
        """Wire pins `a` and `b` (either order): the reader joins the
        writer's signal, or a new one named after the writer."""
        g = self.graph()
        pa, pb = g.pins.get(a), g.pins.get(b)
        if pa is None or pb is None or pa is pb:
            raise HalEditError("Pick two pins.")
        if pa.node == pb.node:
            raise HalEditError("Both pins are on the same node.")
        out, inn = (pa, pb) if pa.dir in ("out", "io") and pb.dir != "out" else (pb, pa)
        if inn.dir == "out":
            raise HalEditError("Both pins are outputs: an output can only go to inputs.")
        if out.dir not in ("out", "io"):
            if out.signal is None and inn.signal is None:
                raise HalEditError("Both pins are inputs: connect an output to an input.")
            if inn.signal is not None and out.signal is None:
                out, inn = inn, out
        if out.type and inn.type and out.type != inn.type and (out.sure and inn.sure):
            raise HalEditError(f"{out.name} is {out.type} and {inn.name} is {inn.type}: "
                               "add a Convert component between them.")
        if inn.signal is not None and inn.signal == out.signal:
            return out.signal
        if inn.name in g.machine_pins:
            return self._join_machine(g, out, inn)
        if out.node.startswith(SIG_PREFIX) and out.signal is not None and self.complete:
            # A complete file: an Input node wired to a pin the machine's
            # files name (esp1.out-01 on esp1-out-01) takes that name.
            name = self._standard_name(g, inn)
            if name and g.signals[out.signal].pins == [out.name]:
                self.rename_signal(out.signal, name)
                g = self.graph()
                out, inn = g.pins[SIG_PREFIX + name], g.pins[inn.name]
        if inn.node.startswith(SIG_PREFIX) and inn.signal is not None:
            # An Output node: the writer joins that signal. A signal with
            # only the writer on it (a container port's, a Monitor's) is
            # left for it.
            alone = out.signal is not None and g.signals[out.signal].pins == [out.name]
            if out.signal is not None and not alone:
                raise HalEditError(f"{out.name} is already on signal {out.signal}; disconnect it first.")
            self._remember()
            if alone:
                self._drop_pin(out.name)
                self._graph = None
            self._append(self._home(out.node, inn.node), [f"net {inn.signal} {out.name}"])
            self._edited()
            return inn.signal
        self._remember()
        if inn.signal is not None or inn.value is not None:
            self._drop_pin(inn.name)
            self._graph = None
        if out.signal is not None:
            sig = out.signal
            line = f"net {sig} {inn.name}"
        else:
            # The machine's own name for it when it has one (esp1-out-01),
            # else one after the writer.
            sig = self._standard_name(g, inn) or self._standard_name(g, out) \
                or self.unique_signal(out.name.replace(".", "-"))
            line = f"net {sig} {out.name} => {inn.name}" if out.sure and inn.sure and out.dir == "out" \
                else f"net {sig} {out.name} {inn.name}"
        self._append(self._home(out.node, inn.node), [line])
        self._edited()
        return sig

    def _standard_name(self, g, pin):
        """The signal the machine's files put `pin` on (esp32_io.hal's
        esp1-out-01 for esp1.out-01), when this graph has none of that
        name yet; else None."""
        if pin.node.startswith(SIG_PREFIX):
            return None
        taken = ((self.context or {}).get("netted") or {}).get(pin.name)
        return taken[0] if taken and taken[0] not in g.signals else None

    def _machine_writers(self, sig):
        """The pins the machine's files write signal `sig` with."""
        ctx = self.context or {}
        return [n for n, (s, _f) in (ctx.get("netted") or {}).items()
                if s == sig and (ctx.get("pins") or {}).get(n, (None, None))[1] in ("out", "io")]

    def _join_machine(self, g, out, inn):
        """Wire `out` to `inn`, a pin the machine's files put on a signal
        (an add-on file): `out` joins that signal; the machine's pin is not
        netted again. An Input node becomes that signal's Input (sets)."""
        sig = inn.signal
        if out.name in g.machine_pins:
            raise HalEditError(f"{out.name} and {inn.name} are on the machine's signals {out.signal} and {sig}: "
                               "HAL can't join two signals.")
        writers = [w for w in self._machine_writers(sig) if w != out.name]
        writers += [p for p in g.signals[sig].pins if p not in g.machine_pins and p != out.name
                    and g.pins[p].sure and g.pins[p].dir in ("out", "io") and p not in writers]
        if out.node.startswith(SIG_PREFIX):
            # The Input node goes: the machine's signal gets this file's
            # sets line, so it is the Input (Set 1 / Set 0 light the LED).
            own = out.signal
            if g.signals[own].pins != [out.name]:
                raise HalEditError(f"{own} has other connections: disconnect them first, or wire them to {sig}.")
            if writers:
                raise HalEditError(f"Signal {sig} already has a writer ({writers[0]}), in the machine's "
                                   "files or here: use another output.")
            value = out.value or "0"
            self._remember()
            hits = [st for st in self._statements()
                    if st.raw[0] in ("net", "sets", "newsig") and st.raw[1:2] == [own]]
            for st in reversed(hits):
                self._rewrite(st, None)
            if own in self.outputs:
                self.outputs.remove(own)
            self._graph = None
            self._append(self._writable()[-1], [f"sets {sig} {value}"])
            self._edited()
            return sig
        if out.dir == "out" and writers:
            raise HalEditError(f"Signal {sig} already has a writer ({writers[0]}), in the machine's "
                               "files or here: use another output.")
        if out.signal is not None and g.signals[out.signal].pins != [out.name]:
            raise HalEditError(f"{out.name} is already on signal {out.signal}; disconnect it first.")
        self._remember()
        if out.signal is not None or out.value is not None:
            self._drop_pin(out.name)
            self._graph = None
        self._append(self._home(out.node), [f"net {sig} {out.name}"])
        self._edited()
        return sig

    def signal_for(self, pin, inputs=False):
        """The signal a Monitor on `pin` watches: the pin's own, or for an
        output on no signal a new one with only that pin on it (`net <sig>
        <pin>`: HAL allows a signal with no reader). Values are per signal
        everywhere (the running HAL, Run, the worked-out view), so an
        unwired output has none to show until it is on one."""
        g = self.graph()
        p = g.pins.get(pin)
        if p is None:
            raise HalEditError("Pick a pin.")
        if p.signal is not None:
            return p.signal
        # inputs: a pin made a container port gets a signal too, so the
        # wire to its panel dot is drawn (an input on a signal nothing
        # writes reads 0, as on none).
        if p.dir == "in" and not inputs:
            raise HalEditError(f"{pin} is an input on no signal: it has no value to watch. "
                               "Monitor the output that drives it, or set it.")
        sig = self._standard_name(g, p) or self.unique_signal(p.name.replace(".", "-"))
        self._remember()
        self._append(self._home(p.node), [f"net {sig} {p.name}"])
        self._edited()
        return sig

    def unique_signal(self, base):
        base = re.sub(r"[^A-Za-z0-9_.\-]", "-", base)[:80] or "sig"
        g, name, n = self.graph(), base, 2
        while name in g.signals or name in g.pins:
            name, n = f"{base}-{n}", n + 1
        return name

    def join_signal(self, pin, sig):
        """Put `pin` on signal `sig` (a wire dropped on the signal's
        rerouter): HAL's rules as for connect()."""
        g = self.graph()
        p, s = g.pins.get(pin), g.signals.get(sig)
        if p is None or s is None:
            raise HalEditError("Drop the wire on a pin or a rerouter.")
        if p.signal == sig:
            return sig
        if s.live_only:
            raise HalEditError(f"Signal {sig} isn't in these files (it comes from a file not read here).")
        if pin in g.machine_pins:
            raise HalEditError(f"{pin} is on the machine's signal {p.signal}: HAL can't put it on a second one.")
        if p.node.startswith(SIG_PREFIX):
            raise HalEditError("Connect an Input or Output node to a pin.")
        if p.dir == "out" and s.writers(g):
            raise HalEditError(f"Signal {sig} already has a writer ({s.writers(g)[0]}).")
        if p.sure and p.type and s.type and p.type != s.type:
            raise HalEditError(f"{pin} is {p.type} and signal {sig} is {s.type}: "
                               "add a Convert component between them.")
        nodes = {g.pins[q].node for q in s.pins}
        self._remember()
        if p.signal is not None or p.value is not None:
            self._drop_pin(pin)
            self._graph = None
        self._append(self._home(p.node, *nodes), [f"net {sig} {pin}"])
        self._edited()
        return sig

    def disconnect(self, pin):
        g = self.graph()
        p = g.pins.get(pin)
        if p is None or p.signal is None:
            raise HalEditError("That pin isn't connected.")
        if p.node.startswith(SIG_PREFIX):
            return self.remove_signal(p.signal)
        if pin in g.machine_pins:
            where = ((self.context or {}).get("netted") or {}).get(pin, (None, "the machine's files"))[1]
            raise HalEditError(f"{pin} is on {p.signal} in {where}, not in this file: "
                               "disconnect the other end of the wire here.")
        self._remember()
        self._drop_pin(pin)
        self._edited()

    def remove_signal(self, sig):
        g = self.graph()
        if sig not in g.signals:
            raise HalEditError(f"No signal {sig}.")
        if g.signals[sig].live_only:
            raise HalEditError(f"Signal {sig} isn't in these files (it comes from a file not read here).")
        self._remember()
        hits = [st for st in self._statements()
                if (st.raw[0] in ("net", "sets", "newsig") and st.raw[1:2] == [sig])
                or (st.raw[0] == "linkps" and st.raw[2:3] == [sig])
                or (st.raw[0] == "linksp" and st.raw[1:2] == [sig])]
        for st in reversed(hits):
            self._rewrite(st, None)
        if sig in self.outputs:
            self.outputs.remove(sig)
        self._edited()

    def rename_signal(self, old, new):
        """Give signal `old` the name `new` in every line that names it
        (net, sets, newsig, linkps / linksp), keeping the rest of each
        line (comments, spacing) as it is."""
        g = self.graph()
        new = (new or "").strip()
        if old not in g.signals:
            raise HalEditError(f"No signal {old}.")
        if g.signals[old].live_only:
            raise HalEditError(f"Signal {old} isn't in these files (it comes from a file not read here).")
        if not valid_name(new):
            raise HalEditError("A signal name is letters, digits, - _ and dots.")
        if new == old:
            return old
        if new in g.signals or new in g.pins:
            raise HalEditError(f"{new} is already a signal or a pin: pick another name.")
        machine = {sig for sig, _f in (self.context or {}).get("netted", {}).values()}
        if old in machine and not self.complete:
            raise HalEditError(f"Signal {old} comes from the machine HAL: rename it there "
                               "(Open machine HAL).")
        hits = [st for st in self._statements()
                if (st.raw[0] in ("net", "sets", "newsig", "linksp") and st.raw[1:2] == [old])
                or (st.raw[0] == "linkps" and st.raw[2:3] == [old])]
        if not hits:
            raise HalEditError(f"Signal {old} isn't in these files.")
        self._remember()
        word = re.compile(r"(?<!\S)" + re.escape(old) + r"(?!\S)")
        for st in hits:
            f = self.files[st.file]
            for i in range(st.first, st.last + 1):
                line = f.lines[i]
                code = line.split("#", 1)[0]
                m = word.search(code)
                if m:
                    f.lines[i] = line[:m.start()] + new + line[m.end():]
                    break
        self.outputs = [new if s == old else s for s in self.outputs]
        self._edited()
        return new

    def remove_from_graph(self, name):
        """Take a node LinuxCNC or a driver makes (lcec.0.1, joint.0...)
        off the graph: its wires and values are taken out of the files (as
        Disconnect does) and the pins added from the HAL tree hidden. The
        component itself stays in HAL. Returns the lines changed."""
        g = self.graph()
        node = g.nodes.get(name)
        if node is None:
            raise HalEditError("No such node.")
        pins = [p.name for p in node.pins.values()]
        kept = set(pins)
        hits = [st for st in self._statements()
                if st.raw[0] in ("net", "linkps", "linksp", "setp") and kept & set(st.raw[1:])]
        if any(g.signals[p.signal].live_only for p in node.pins.values()
               if p.signal is not None and p.signal in g.signals):
            raise HalEditError(f"{name} is wired in a file not read here: it can't be taken off the graph.")
        if hits:
            self._remember()
            for pin in pins:
                self._drop_pin(pin)
        self.hide_pins(pins)
        self._edited()
        return len(hits)

    def set_value(self, pin, text):
        g = self.graph()
        p = g.pins.get(pin)
        if p is None:
            raise HalEditError("No such pin.")
        if p.node.startswith(SIG_PREFIX):
            value = check_value(p.type or "float", text)
            self._remember()
            hits = [st for st in self._statements() if st.raw[0] == "sets" and st.raw[1:2] == [p.signal]]
            if hits:
                self._rewrite(hits[-1], ["sets", p.signal, value])
            else:
                self._append(self._home(p.node), [f"sets {p.signal} {value}"])
            self._edited()
            return
        if p.signal is not None:
            raise HalEditError(f"Signal {p.signal} drives {pin}: disconnect it to give it a value.")
        if p.dir == "out":
            raise HalEditError("An output's value comes from its component.")
        value = check_value(p.type or "float", text)
        self._remember()
        hits = [st for st in self._statements() if st.raw[0] == "setp" and st.raw[1:2] == [pin]]
        if hits:
            self._rewrite(hits[-1], ["setp", pin, value])
        else:
            self._append(self._home(p.node), [f"setp {pin} {value}"])
        self._edited()

    def clear_value(self, pin):
        hits = [st for st in self._statements() if st.raw[0] == "setp" and st.raw[1:2] == [pin]]
        if not hits:
            raise HalEditError("That pin has no value set.")
        self._remember()
        for st in reversed(hits):
            self._rewrite(st, None)
        self._edited()

    def add_component(self, comp, thread="servo-thread"):
        """A new instance of catalog component `comp`: its loadrt grows
        (count=N+1, or one more of names=), or a new loadrt; an addf puts it
        in `thread`. Returns the instance's name."""
        if comp not in cat.COMPONENTS:
            raise HalEditError(f"Unknown component: {comp}")
        if not valid_name(thread):
            raise HalEditError("Bad thread name.")
        g = self.graph()
        files = self._writable()
        loaded_by = (self.context or {}).get("loads", {}).get(comp)
        in_part = self.complete and comp in g.loadrt and _in_setup(self.files[0].lines, g.loadrt[comp])
        if in_part:
            raise HalEditError(f"{comp} is loaded here for the machine's own instances "
                               "(in the loaded part); use one of them, or add it on the machine HAL.")
        if loaded_by is not None and comp not in g.loadrt and not self.complete:
            # LinuxCNC can't load a component twice: a new instance belongs
            # in the file that loads it.
            raise HalEditError(f"{comp} is already loaded by {loaded_by or 'the machine HAL'}, and "
                               "LinuxCNC can't load it twice. Add it on the machine HAL "
                               "(Open machine HAL) instead.")
        self._remember()
        st = g.loadrt.get(comp)
        if st is not None and st.file in files:
            _c, names, how = _load_instances(st.words)
            names = names or []
            if how == "names":
                inst = self._unique_node(f"{comp}-{len(names) + 1}".replace("_", "-"))
                words = [w if not w.startswith("names=") else "names=" + ",".join(names + [inst])
                         for w in st.raw]
            else:
                # With TWOPASS this is the last of several count= lines:
                # the new one is numbered after every instance of comp.
                total = sum(1 for c in g.instances.values() if c == comp)
                inst = f"{comp}.{max(total, len(names))}"
                key = count_word(comp)
                words = [w for w in st.raw if not w.startswith(key + "=")] + [f"{key}={len(names) + 1}"]
            self._rewrite(st, words)
            index = st.file
        elif st is not None:
            self._undo.pop()
            raise HalEditError(f"{comp} is loaded in a file not read here.")
        else:
            inst = f"{comp}.0"
            index = files[0]
            self._append(index, [f"loadrt {comp} {count_word(comp)}=1"])
        funct = cat.COMPONENTS[comp][3]
        self._append(index, [f"addf {inst + ('.' + funct if funct else '')} {thread}"])
        self._edited()
        return inst

    def _unique_node(self, base):
        g, name, n = self.graph(), base, 2
        while name in g.nodes or name in g.instances:
            name, n = f"{base}-{n}", n + 1
        return name

    def remove_node(self, name):
        """Remove a node: an Input / Output node's signal, or a catalog
        component instance (its wires, values, addf and loadrt share)."""
        g = self.graph()
        node = g.nodes.get(name)
        if node is None:
            raise HalEditError("No such node.")
        if node.kind != "comp":
            return self.remove_signal(node.title)
        # The loadrt line that makes it: with TWOPASS one of several.
        st = g.load_of.get(name) if node.comp else None
        if st is None or name not in g.instances:
            raise HalEditError(f"{name} is made by LinuxCNC or a driver: it can't be removed here.")
        _c, names, how = _load_instances(st.words)
        if how != "names":
            numbered = sorted((i for i, c in g.instances.items() if c == node.comp and i.startswith(node.comp + ".")),
                              key=natural_key)
            if numbered and numbered[-1] != name:
                raise HalEditError(f"Only the last {node.comp} ({numbered[-1]}) can be removed: "
                                   "the others are numbered after it.")
        self._remember()
        for pin in list(node.pins):
            self._drop_pin(node.pins[pin].name)
            self._graph = None
        hits = [s for s in self._statements() if s.raw[0] == "addf" and len(s.raw) > 1
                and (s.raw[1] == name or s.raw[1].startswith(name + "."))]
        for s in reversed(hits):
            self._rewrite(s, None)
        st = build_graph(self.files, self.ini).load_of.get(name)
        # A count= line only says how many: one fewer (its numbers can
        # differ from the instance's own with TWOPASS).
        rest = [n for n in names if n != name] if how == "names" else names[:-1]
        if not rest:
            self._rewrite(st, None)
        elif how == "names":
            self._rewrite(st, [w if not w.startswith("names=") else "names=" + ",".join(rest) for w in st.raw])
        else:
            key = count_word(node.comp)
            self._rewrite(st, [w for w in st.raw if not w.startswith(key + "=")] + [f"{key}={len(rest)}"])
        self._edited()

    def import_file(self, path):
        """Load another HAL file's nodes into this one (Load HAL file as
        container): its catalog components become new instances here (so
        and2.0 there may be and2.3 here), its signals keep their names
        unless taken (then name-2...), its Input / Output nodes, sets and
        setp values come too; pins of LinuxCNC and the drivers keep their
        names. One undo step. Returns (the new nodes, the components it
        loads that aren't in the catalog: kept by name, as the machine
        must load them)."""
        src = HalDocument.open_file(Path(path), ini=self.ini).graph()
        before = set(self.graph().nodes)
        undo_len = len(self._undo)
        kept = []
        rename = {}
        try:
            for node in sorted(src.nodes.values(), key=lambda n: natural_key(n.name)):
                if node.kind != "comp" or not node.loaded:
                    continue
                if node.comp in cat.COMPONENTS:
                    thread = node.thread if node.thread and valid_name(node.thread) else "servo-thread"
                    rename[node.name] = self.add_component(node.comp, thread)
                else:
                    kept.append(node.name)
            if len(self._undo) == undo_len:
                self._remember()

            def mapped(full):
                pin = src.pins[full]
                return f"{rename[pin.node]}.{pin.short}" if pin.node in rename else full

            graph = self.graph()
            used = set(graph.signals) | set(graph.pins)
            lines = []
            for name, sig in src.signals.items():
                new, n = name, 2
                while new in used:
                    new, n = f"{name}-{n}", n + 1
                used.add(new)
                real = [p for p in sig.pins if not p.startswith(SIG_PREFIX) and p in src.pins]
                if real:
                    writers = [p for p in real if src.pins[p].dir in ("out", "io")]
                    order = [mapped(p) for p in writers[:1] + [p for p in real if p not in writers[:1]]]
                    if writers and src.pins[writers[0]].dir == "out" and len(order) > 1:
                        lines.append(f"net {new} {order[0]} => {' '.join(order[1:])}")
                    else:
                        lines.append(f"net {new} {' '.join(order)}")
                elif sig.type in NODE_TYPES:
                    lines.append(f"newsig {new} {sig.type}")
                else:
                    continue
                if sig.value is not None:
                    lines.append(f"sets {new} {check_value(sig.type or 'float', sig.value)}")
                node = src.nodes.get(SIG_PREFIX + name)
                if node is not None and node.kind == "output" and new not in self.outputs:
                    self.outputs.append(new)
            for full, pin in src.pins.items():
                if pin.value is None or pin.signal is not None or full.startswith(SIG_PREFIX):
                    continue
                value = pin.value if pin.value.startswith("[") else check_value(pin.type or "float", pin.value)
                lines.append(f"setp {mapped(full)} {value}")
            for line in lines:
                if any(c in line for c in "\n\r;$`"):
                    raise HalEditError(f"Unexpected text in {Path(path).name}: {line[:60]}")
            self._append(self._writable()[-1], lines)
            self._edited()
        except (HalEditError, KeyError, ValueError) as exc:
            if len(self._undo) > undo_len:
                files, outputs = self._undo[undo_len]
                for f, old in zip(self.files, files):
                    f.lines[:] = old
                self.outputs = list(outputs)
                del self._undo[undo_len:]
                self._edited()
            raise exc if isinstance(exc, HalEditError) else HalEditError(f"Can't load {Path(path).name}: {exc}")
        # The components, signals and lines just added: one undo step.
        del self._undo[undo_len + 1:]
        new_nodes = sorted(set(self.graph().nodes) - before, key=natural_key)
        return new_nodes, kept

    def add_signal_node(self, kind, hal_type, name=None):
        """An Input (`sets`, value 0) or Output node: a new signal of
        `hal_type`. Returns the node's name."""
        if kind not in ("input", "output") or hal_type not in NODE_TYPES:
            raise HalEditError("Pick Input or Output and a type.")
        if name is not None and not valid_name(name):
            raise HalEditError("A signal name is letters, digits, - _ and dots.")
        sig = self.unique_signal(name or f"{kind}-{hal_type}")
        self._remember()
        index = self._writable()[-1]
        lines = [f"newsig {sig} {hal_type}"]
        if kind == "input":
            lines.append(f"sets {sig} 0")
        else:
            self.outputs.append(sig)
        self._append(index, lines)
        self._edited()
        return SIG_PREFIX + sig


# -- a HAL file linked as a container (TWOPASS) -------------------------------
#
# "Load HAL file as container" copies a file into the open one. Linking
# keeps it its own [HAL] HALFILE instead, a module several machines can
# share: with TWOPASS its loadrt lines merge with the machine's. That
# needs names= everywhere for its components: TWOPASS numbers a count=
# line's instances after every earlier file's (the file's and2.0 would be
# the machine's), and refuses count= mixed with names= across files. So
# the file's count= loads become names= prefixed by the file's name, and
# the machine's count= loads of the same components become names= with
# their own names (and2.0, and2.1: the same pins and functions).

# Pins that exist only once the screen runs (POSTGUI_HALFILE): TWOPASS
# doesn't cover those files, so a file using them can't be linked.
_POSTGUI_PINS = ("halui.", "lyemna-ui.", "pyvcp.", "gladevcp.", "axisui.", "qtdragon.", "gmoccapy.")
_LINK_PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*\.hal")
HAL_NAME_LEN = 47                       # hal.h: the longest pin name


@dataclass
class LinkPlan:
    """What linking a file would change, worked out before anything is
    written (plan_link), shown to the user, then written (apply_link)."""
    ini_path: Path
    path: Path
    rel: str                            # the HALFILE value, relative to the ini
    twopass: bool                       # TWOPASS is turned on
    file_lines: list = None             # the file with names= (None: unchanged)
    renames: dict = field(default_factory=dict)       # its instance -> new name
    machine: dict = field(default_factory=dict)       # machine file path -> (label, lines, [old -> new])
    notes: list = field(default_factory=list)         # warnings that don't stop it

    def changes(self):
        """The changes in plain lines, for the confirmation."""
        out = []
        if self.twopass:
            out.append(f"{self.ini_path.name}: [HAL] TWOPASS = on (every HALFILE's loadrt lines are "
                       "loaded first, then the rest)")
        out.append(f"{self.ini_path.name}: HALFILE = {self.rel}, after the machine's HAL files")
        if self.renames:
            out.append(f"{self.path.name}: " + ", ".join(f"{a} → {b}" for a, b in self.renames.items()))
        for label, _lines, edits in self.machine.values():
            out.extend(f"{label}: {e}" for e in edits)
        return out


def ini_with_halfile(text, rel, twopass):
    """The ini's text with `HALFILE = rel` after its last HALFILE, and
    TWOPASS = on when `twopass` (other lines as they were)."""
    lines = text.splitlines()
    section, hal_at, last_halfile, twopass_at = None, None, None, None
    for i, line in enumerate(lines):
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            section = t[1:-1].strip()
            if section == "HAL" and hal_at is None:
                hal_at = i
            continue
        if section != "HAL" or not t or t[0] in "#;" or "=" not in t:
            continue
        key, value = (x.strip() for x in t.split("=", 1))
        if key == "HALFILE":
            last_halfile = i
            if value.split()[:1] == [rel]:
                raise HalEditError(f"The ini already loads {rel}.")
        elif key == "TWOPASS":
            twopass_at = i
    if hal_at is None or last_halfile is None:
        raise HalEditError("The ini has no [HAL] HALFILE line to put the file after.")
    lines[last_halfile + 1:last_halfile + 1] = ["# Linked as a container on the HAL page.", f"HALFILE = {rel}"]
    if twopass:
        if twopass_at is not None:
            lines[twopass_at] = "TWOPASS = on"
        else:
            lines.insert(hal_at + 1, "TWOPASS = on")
    return "\n".join(lines) + "\n"


def _rename_refs(line, renames):
    """`line` with each old instance name, as a whole name or a pin's
    start (and2.0 in and2.0.out, not in and2.01), made the new one."""
    for old, new in renames.items():
        line = re.sub(r"(?<![\w.\-])" + re.escape(old) + r"(?=[.\s#]|$)", new, line)
    return line


def _replace_statements(lines, edits):
    """`lines` with each (Statement, new text) put on one line in place of
    its lines (a "\\" continuation becomes one line), last first."""
    out = list(lines)
    for st, text in sorted(edits, key=lambda e: e[0].first, reverse=True):
        indent = out[st.first][:len(out[st.first]) - len(out[st.first].lstrip())]
        out[st.first:st.last + 1] = [indent + text]
    return out


def plan_link(doc, path):
    """The LinkPlan for linking HAL file `path` to the machine `doc`
    (HalDocument.open_machine), or HalEditError saying why it can't be."""
    if doc.ini_path is None:
        raise HalEditError("Open the machine HAL to link a file to it.")
    if doc.changed_files():
        raise HalEditError("The machine HAL has changes that aren't saved: Save or Revert them first.")
    ini_path = Path(doc.ini_path)
    path = Path(path).resolve()
    try:
        rel = path.relative_to(ini_path.parent.resolve()).as_posix()
    except ValueError:
        raise HalEditError(f"{path.name} must be in the machine's folder ({ini_path.parent.name}/) "
                           "or a folder in it.") from None
    if not _LINK_PATH.fullmatch(rel) or ".." in rel.split("/"):
        raise HalEditError(f"{rel}: a linked file's path is letters, digits, - _ . / and ends in .hal.")
    if any(f.path and Path(f.path).resolve() == path for f in doc.files):
        raise HalEditError(f"The machine already loads {path.name}.")
    src = _read_hal(path, rel, "halfile")
    if not src.readable:
        raise HalEditError(f"{path.name}: {src.note}")
    if SETUP_START in src.lines:
        raise HalEditError(f"{path.name} is a complete file (it replaces the machine's HAL): it can't be "
                           "linked as a part of it.")
    sts = statements(src.lines, 0, doc.ini)
    for st in sts:
        late = [w for w in st.words[1:] if w.startswith(_POSTGUI_PINS)]
        if late:
            raise HalEditError(f"{path.name}:{st.first + 1} uses {late[0]}, which exists only once the screen "
                               "runs (a POSTGUI_HALFILE, which TWOPASS doesn't cover). Load it as a copy instead.")

    machine = doc.graph()
    plan = LinkPlan(ini_path, path, rel, twopass=not machine.twopass)
    prefix = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-") or "container"
    taken = set(machine.instances)
    file_edits, machine_edits, comps = [], {}, set()
    for st in sts:
        if st.words[0] != "loadrt" or len(st.words) < 2:
            continue
        comp, names, how = _load_instances(st.words)
        if comp in comps:
            raise HalEditError(f"{path.name} loads {comp} on two lines: one loadrt per component, please.")
        comps.add(comp)
        if how != "names" and names:
            if comp in _COUNT_WORDS:
                raise HalEditError(f"{comp} is loaded with num_chan= here; linking it with names= isn't "
                                   "supported yet. Load the file as a copy instead.")
            new = [f"{prefix}-{comp.replace('_', '-')}-{i}" for i in range(len(names))]
            plan.renames.update(zip(names, new))
            words = [w for w in st.raw if not w.startswith(("count=", "num_chan="))] + ["names=" + ",".join(new)]
            file_edits.append((st, " ".join(words)))
            names = new
        entry = cat.COMPONENTS.get(comp)
        for name in names or ():
            if name in taken:
                raise HalEditError(f"{name} is in the machine's HAL already: rename it in {path.name}.")
            longest = max((len(f"{name}.{short}") for short, _k, _d in entry[2]), default=0) if entry else 0
            if longest > HAL_NAME_LEN:
                raise HalEditError(f"{name}'s pins would pass HAL's {HAL_NAME_LEN} characters: give "
                                   f"{path.name} a shorter name.")
        # The machine's loads of the same component, to names= too.
        for mst in machine.loadrt_lines.get(comp, ()):
            mfile = doc.files[mst.file]
            if mfile.kind == "postgui":
                raise HalEditError(f"{mfile.label} (a POSTGUI_HALFILE) loads {comp} too: LinuxCNC would load "
                                   "it twice. Load the file as a copy instead.")
            _c, own, mhow = _load_instances(mst.words)
            if mhow == "names" or not own:
                continue
            if comp in _COUNT_WORDS:
                raise HalEditError(f"The machine loads {comp} with num_chan=; linking it with names= isn't "
                                   "supported yet. Load the file as a copy instead.")
            mine = [i for i, s in machine.load_of.items() if s is mst]
            words = [w for w in mst.raw if not w.startswith(("count=", "num_chan="))] + ["names=" + ",".join(mine)]
            machine_edits.setdefault(mst.file, []).append((mst, " ".join(words)))
    if file_edits:
        rewritten = {st.first for st, _t in file_edits}
        renamed = [line if i in rewritten else _rename_refs(line, plan.renames) for i, line in enumerate(src.lines)]
        plan.file_lines = _replace_statements(renamed, file_edits)
    for index, edits in machine_edits.items():
        f = doc.files[index]
        plan.machine[f.path] = (f.label, _replace_statements(f.lines, edits),
                                [f"{' '.join(st.raw)} → {text}" for st, text in edits])

    # The machine as it would be: anything new LinuxCNC would refuse stops it.
    files = [HalFile(f.path, f.label, f.kind, list(plan.machine[f.path][1]) if f.path in plan.machine
                     else list(f.lines), f.note) for f in doc.files]
    last = max((i for i, f in enumerate(files) if f.kind == "halfile"), default=len(files) - 1)
    files.insert(last + 1, HalFile(str(path), rel, "halfile", list(plan.file_lines or src.lines)))
    ini = {k: list(v) for k, v in doc.ini.items()}
    ini.setdefault("HAL", []).append(("TWOPASS", "on"))
    before = {p.text for p in machine.problems if p.level == "error"}
    after = [p.text for p in build_graph(files, ini).problems if p.level == "error" and p.text not in before]
    if after:
        raise HalEditError("Linked, LinuxCNC would refuse it:\n" + "\n".join("• " + t for t in after[:6]))
    unread = [f.label for f in doc.files if not f.readable]
    if unread and comps:
        plan.notes.append(f"Not read here: {', '.join(unread)}. If one loads {', '.join(sorted(comps))} "
                          "with count=, TWOPASS refuses the mix: check that LinuxCNC starts.")
    return plan


def apply_link(plan):
    """Write what `plan` says: the file and the machine's HAL files first
    (each old one kept as .bak), the ini last, so a failure part way
    leaves the ini on its old files. Takes effect at the next start."""
    def write(path, text):
        path = Path(path)
        if path.exists():
            write_atomic(path.with_name(path.name + ".bak"), path.read_text(encoding="utf-8", errors="replace"))
        write_atomic(path, text)

    if plan.file_lines is not None:
        write(plan.path, "\n".join(plan.file_lines) + "\n")
    for target, (_label, lines, _edits) in plan.machine.items():
        write(target, "\n".join(lines) + "\n")
    text = Path(plan.ini_path).read_text(encoding="utf-8", errors="replace")
    write(plan.ini_path, ini_with_halfile(text, plan.rel, plan.twopass))

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Draw the diagrams of the HAL examples (examples/hal/<name>/).

    python3 tools/make_hal_example_diagrams.py [name ...]

For each example folder it writes:
  graph.svg   the example's HAL file as nodes and wires, read with the
              HAL section's own parser (cnc_ui/hal_graph.py) and laid out
              with its Arrange by flow, so the drawing always matches the
              file. An ESP32 example is read after the simulator's HAL
              files, so the board (esp1) and halui show as the nodes the
              example joins.
  wiring.svg  how to wire the real parts, for the examples that have any
              (the WIRING table below).

Rerun it after changing an example's .hal file or its WIRING entry. No Qt:
the SVG text is written by hand, and its sizes estimated, so it runs
anywhere (and the same on the Pi and the Windows PC).
"""

import argparse
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cnc_ui import hal_graph, node_graph  # noqa: E402

EXAMPLES = ROOT / "examples" / "hal"
SIM_INI = ROOT / "lyemna_sim.ini"

# Document colours (these SVGs are docs, not widgets: theme.py doesn't
# apply). Light background so they print and show on GitHub.
BG = "#ffffff"
INK = "#1d2733"
MUTED = "#5d6b7a"
CARD = "#f4f7fa"
EDGE = "#b9c4cf"
HEAD = {                      # card header by role
    "logic": "#2f6f9f",       # the example's own components
    "board": "#1f8a70",       # the ESP32 board (esp1)
    "machine": "#6b4fa0",     # halui, motion, iocontrol...
    "ethercat": "#6d7782",    # lcec terminals
    "input": "#b7791f",       # Input nodes (a signal set by hand)
    "output": "#b04a4a",      # Output nodes
}
ROLE_TEXT = {
    "logic": "this example's components",
    "board": "ESP32 test board (esp32_io.hal)",
    "machine": "LinuxCNC (halui, motion, iocontrol)",
    "ethercat": "EtherCAT terminals (lcec)",
    "input": "Input node: a signal you set (Set 1 / Set 0 / Press)",
    "output": "Output node",
}
WIRE = {"bit": "#2e9d5b", "float": "#2f6fb0", "s32": "#c07a1a", "u32": "#c07a1a"}
FONT = "DejaVu Sans, Arial, sans-serif"

ROW = 20          # one pin row
HEAD_H = 26       # card title
PAD = 10
CHAR = 6.6        # width of one 12 px character, near enough


SUBTITLE = ("HAL nodes and wires, drawn from the .hal file (tools/make_hal_example_diagrams.py). "
            "Wire labels are signal names.")


def text_w(text, size=12):
    return len(text) * CHAR * size / 12


# -- graph.svg ---------------------------------------------------------------

def _role(node):
    if node.kind == "input":
        return "input"
    if node.kind == "output":
        return "output"
    if re.fullmatch(r"esp\d{1,2}", node.name):       # esp32_io.py's names
        return "board"
    if node.name.startswith("lcec"):
        return "ethercat"
    if node.comp is None:
        return "machine"
    return "logic"


def read_example(hal_path):
    """(graph, node names of the example, its file's index). An example
    that joins the ESP32 board's signals is read after the simulator's
    HAL files, where those signals and halui's are made."""
    text = hal_path.read_text(encoding="utf-8")
    ex = hal_graph._read_hal(hal_path, hal_path.name, "file")
    if not ex.readable:
        raise SystemExit(f"{hal_path}: {ex.note}")
    files, ini = [], {}
    if "esp1-" in text:
        files, ini = hal_graph.machine_files(SIM_INI)
        # Leave out the examples the sim ini loads today (switched on and
        # off while trying them), so the drawing doesn't change with it.
        files = [f for f in files if not f.path or EXAMPLES.resolve() not in Path(f.path).parents]
    doc = hal_graph.HalDocument(files + [ex], ini)
    g = doc.graph()
    return g, len(files)


def pick(g, index):
    """{node: [kept pins]}: the example's own nodes with their wired or
    set pins, and from the other files only the pins the example joins:
    a signal's writer, and the readers of a signal the example writes
    (the board's LED pins)."""
    own = {n.name for n in g.nodes.values() if n.file == index}
    touched = set()
    for name in own:
        for pin in g.nodes[name].pins.values():
            if pin.signal:
                touched.add(pin.signal)
    keep = {}
    for node in g.nodes.values():
        pins = []
        for pin in node.pins.values():
            if node.name in own:
                if pin.signal or pin.value is not None:
                    pins.append(pin)
                continue
            if pin.signal not in touched:
                continue
            sig = g.signals[pin.signal]
            writers = sig.writers(g)
            if pin.dir in ("out", "io") or (writers and all(g.pins[w].node in own for w in writers)):
                pins.append(pin)
        if pins:
            keep[node.name] = pins
    return keep


def _cards(node, pins):
    """[(key, card)]: one card per node, or two for a board or machine
    node that both feeds the example and is fed by it (the ESP32's
    button and LED pins): its pins it writes on the left, the pins it
    reads on the right, so no wire runs backwards."""
    ins = [p for p in pins if p.dir not in ("out", "io")]
    outs = [p for p in pins if p.dir in ("out", "io")]
    if ins and outs and _role(node) in ("board", "machine", "ethercat"):
        return [(f"{node.name}#writes", _card(node, outs, f"{node.title}  (writes)")),
                (f"{node.name}#reads", _card(node, ins, f"{node.title}  (reads)"))]
    return [(node.name, _card(node, pins))]


def _card(node, pins, title=None):
    ins = [p for p in pins if p.dir not in ("out", "io")]
    outs = [p for p in pins if p.dir in ("out", "io")]

    def label(p):
        return f"{p.short} = {p.value}" if p.value is not None and not p.signal else p.short

    if title is None:
        title = node.title + (f"  ({node.comp})" if node.comp and node.comp != node.title else "")
    in_w = max((text_w(label(p)) for p in ins), default=0)
    out_w = max((text_w(label(p)) for p in outs), default=0)
    w = max(text_w(title, 13) * 1.12 + 2 * PAD, in_w + out_w + 3 * PAD + 12, 110)   # bold title
    h = HEAD_H + max(len(ins), len(outs), 1) * ROW + 6
    return {"node": node, "ins": ins, "outs": outs, "title": title, "w": w, "h": h, "label": label}


def graph_svg(g, keep, title):
    cards, card_of = {}, {}
    for name, pins in keep.items():
        for key, card in _cards(g.nodes[name], pins):
            cards[key] = card
            for p in card["ins"] + card["outs"]:
                card_of[p.name] = key
    kept_pins = set(card_of)
    weight = {}
    wires = []
    for sig in g.signals.values():
        pins = [p for p in sig.pins if p in kept_pins]
        writers = [p for p in pins if g.pins[p].dir in ("out", "io")]
        if not writers or len(pins) < 2:
            continue
        src = writers[0]
        for p in pins:
            if p == src:
                continue
            wires.append((sig, src, p))
            a, b = card_of[src], card_of[p]
            if a != b:
                weight[(a, b)] = weight.get((a, b), 0) + 1
    sizes = {n: (c["w"], c["h"]) for n, c in cards.items()}
    pos = node_graph.layered_layout(sorted(cards, key=node_graph.natural_key), weight, sizes,
                                    gap_x=150.0, gap_y=36.0, max_height=900.0)
    top, left = 70.0, 30.0
    anchor = {}
    for name, c in cards.items():
        x, y = pos[name]
        x, y = x + left, y + top
        c["x"], c["y"] = x, y
        for i, p in enumerate(c["ins"]):
            anchor[p.name] = (x, y + HEAD_H + i * ROW + ROW / 2 + 2)
        for i, p in enumerate(c["outs"]):
            anchor[p.name] = (x + c["w"], y + HEAD_H + i * ROW + ROW / 2 + 2)
    # A signal with no other pin here (an example's result, tl-red) gets
    # a short stub with its name, so the drawing still says what it is.
    wired = {p for _sig, a, b in wires for p in (a, b)}
    stubs = [p for p in kept_pins if g.pins[p].signal and p not in wired]
    width = max(c["x"] + c["w"] for c in cards.values()) + 40
    for p in stubs:
        if g.pins[p].dir in ("out", "io"):
            width = max(width, anchor[p][0] + 40 + text_w(g.pins[p].signal, 10) + 30)
    roles = sorted({_role(c["node"]) for c in cards.values()}, key=list(HEAD).index)
    legend_y = max(c["y"] + c["h"] for c in cards.values()) + 40
    height = legend_y + 22 * len(roles) + 30
    width = max(width, left + text_w(SUBTITLE) + 40)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
           f'viewBox="0 0 {width:.0f} {height:.0f}" font-family="{FONT}">',
           f'<rect width="100%" height="100%" fill="{BG}"/>',
           f'<text x="{left}" y="32" font-size="18" font-weight="bold" fill="{INK}">{escape(title)}</text>',
           f'<text x="{left}" y="52" font-size="12" fill="{MUTED}">{escape(SUBTITLE)}</text>']
    # Wires under the cards.
    labelled = set()
    for sig, src, dst in wires:
        (x1, y1), (x2, y2) = anchor[src], anchor[dst]
        colour = WIRE.get(sig.type or g.pins[src].type, MUTED)
        dx = max(50.0, abs(x2 - x1) / 2)
        out.append(f'<path d="M{x1:.1f},{y1:.1f} C{x1 + dx:.1f},{y1:.1f} {x2 - dx:.1f},{y2:.1f} '
                   f'{x2:.1f},{y2:.1f}" fill="none" stroke="{colour}" stroke-width="2"/>')
        if sig.name not in labelled:
            labelled.add(sig.name)
            out.append(f'<text x="{x1 + 6:.1f}" y="{y1 - 5:.1f}" font-size="10" fill="{colour}">'
                       f'{escape(sig.name)}</text>')
    for p in sorted(stubs):
        (x1, y1), pin = anchor[p], g.pins[p]
        colour = WIRE.get(pin.type, MUTED)
        if pin.dir in ("out", "io"):
            out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x1 + 36:.1f}" y2="{y1:.1f}" stroke="{colour}" '
                       f'stroke-width="2"/>')
            out.append(f'<text x="{x1 + 40:.1f}" y="{y1 + 4:.1f}" font-size="10" fill="{colour}">'
                       f'{escape(pin.signal)}</text>')
        else:
            out.append(f'<line x1="{x1 - 36:.1f}" y1="{y1:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{colour}" '
                       f'stroke-width="2"/>')
            out.append(f'<text x="{x1 - 40:.1f}" y="{y1 + 4:.1f}" font-size="10" fill="{colour}" '
                       f'text-anchor="end">{escape(pin.signal)}</text>')
    for c in cards.values():
        x, y, w, h = c["x"], c["y"], c["w"], c["h"]
        head = HEAD[_role(c["node"])]
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" '
                   f'fill="{CARD}" stroke="{EDGE}"/>')
        out.append(f'<path d="M{x:.1f},{y + HEAD_H:.1f} V{y + 6:.1f} Q{x:.1f},{y:.1f} {x + 6:.1f},{y:.1f} '
                   f'H{x + w - 6:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + 6:.1f} V{y + HEAD_H:.1f} Z" '
                   f'fill="{head}"/>')
        out.append(f'<text x="{x + PAD:.1f}" y="{y + 18:.1f}" font-size="13" font-weight="bold" '
                   f'fill="#ffffff">{escape(c["title"])}</text>')
        for p in c["ins"]:
            ax, ay = anchor[p.name]
            colour = WIRE.get(p.type, MUTED)
            out.append(f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="4" fill="{colour}"/>')
            out.append(f'<text x="{ax + PAD:.1f}" y="{ay + 4:.1f}" font-size="12" fill="{INK}">'
                       f'{escape(c["label"](p))}</text>')
        for p in c["outs"]:
            ax, ay = anchor[p.name]
            colour = WIRE.get(p.type, MUTED)
            out.append(f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="4" fill="{colour}"/>')
            out.append(f'<text x="{ax - PAD:.1f}" y="{ay + 4:.1f}" font-size="12" fill="{INK}" '
                       f'text-anchor="end">{escape(c["label"](p))}</text>')
    for i, role in enumerate(roles):
        ly = legend_y + i * 22
        out.append(f'<rect x="{left}" y="{ly - 11}" width="14" height="14" rx="3" fill="{HEAD[role]}"/>')
        out.append(f'<text x="{left + 22}" y="{ly}" font-size="12" fill="{MUTED}">{escape(ROLE_TEXT[role])}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


# -- wiring.svg --------------------------------------------------------------
#
# Each panel is a list of rows; each row a chain of parts drawn left to
# right and joined by a wire:
#   ("box", text)          a terminal: a board pin, a supply, a module pin
#   ("res", text)          a resistor
#   ("led", colour, text)  an LED, anode on the left (long leg)
#   ("button", text)       a push button (normally open)
#   ("nc", text)           a normally closed contact (an E-stop button)
#   ("lamp", colour, text) a 24 V lamp
#   ("note", text)         grey text after the row

LED = {"red": "#d93b3b", "yellow": "#e0b000", "green": "#2e9d5b", "white": "#d0d6dc"}

WIRING = {
    "esp32_push_button": {
        "title": "Push button and LED on the ESP32 test board",
        "panels": [
            ("Breadboard (3.3 V, no other supply)", [
                [("box", "GPIO 7 (esp1.in-01)"), ("button", "push button"), ("box", "GND")],
                [("box", "GPIO 15 (esp1.out-01)"), ("res", "220 Ω"), ("led", "red", "LED"), ("box", "GND")],
            ]),
        ],
        "notes": [
            "The button needs no resistor: the ESP32 pulls the pin up inside.",
            "LED: long leg (+) to the resistor, short leg (flat side) to GND.",
            "Every pin is 3.3 V: never connect 5 V or 24 V to the board.",
        ],
    },
    "esp32_stack_light": {
        "title": "Stack light and STOP / RESET / RUN buttons on the ESP32 test board",
        "panels": [
            ("A. Try it with three LEDs (breadboard, 3.3 V)", [
                [("box", "GPIO 17 (esp1.out-03)"), ("res", "220 Ω"), ("led", "red", "red LED"), ("box", "GND")],
                [("box", "GPIO 18 (esp1.out-04)"), ("res", "220 Ω"), ("led", "yellow", "yellow LED"), ("box", "GND")],
                [("box", "GPIO 21 (esp1.out-05)"), ("res", "220 Ω"), ("led", "green", "green LED"), ("box", "GND")],
                [("box", "GPIO 9 (esp1.in-03)"), ("button", "STOP (red)"), ("box", "GND")],
                [("box", "GPIO 10 (esp1.in-04)"), ("button", "RESET (yellow)"), ("box", "GND")],
                [("box", "GPIO 11 (esp1.in-05)"), ("button", "RUN (green)"), ("box", "GND")],
            ]),
            ("B. A real 24 V tower (common +24 V, NPN), through a ULN2803A", [
                [("box", "GPIO 17 (esp1.out-03)"), ("box", "ULN2803A IN1 (pin 1) ⇒ OUT1 (pin 18)"),
                 ("lamp", "red", "tower red wire"), ("box", "tower common (+24 V)")],
                [("box", "GPIO 18 (esp1.out-04)"), ("box", "ULN2803A IN2 (pin 2) ⇒ OUT2 (pin 17)"),
                 ("lamp", "yellow", "tower yellow wire"), ("box", "tower common (+24 V)")],
                [("box", "GPIO 21 (esp1.out-05)"), ("box", "ULN2803A IN3 (pin 3) ⇒ OUT3 (pin 16)"),
                 ("lamp", "green", "tower green wire"), ("box", "tower common (+24 V)")],
                [("box", "tower common wire"), ("box", "+24 V supply")],
                [("box", "ULN2803A COM (pin 10)"), ("box", "+24 V supply")],
                [("box", "ULN2803A GND (pin 9)"), ("box", "0 V of the 24 V supply"), ("box", "ESP32 GND")],
            ]),
        ],
        "notes": [
            "Wire colours differ between towers: read the tower's label or datasheet.",
            "A tower with common 0 V (PNP) needs a relay module or a high-side driver instead of the ULN2803A.",
            "The ESP32's GND and the 24 V supply's 0 V must be joined. Never let 24 V reach an ESP32 pin.",
            "Buttons: momentary, normally open, between the pin and GND, no resistor (the ESP32 pulls up).",
            "STOP is a software E-stop like the screen's: NOT a safety device. The real E-stop stays hard-wired.",
        ],
    },
    "work_lamp": {
        "title": "Work lamp: an EtherCAT input switches an EtherCAT output",
        "panels": [
            ("24 V field wiring (the machine's terminals)", [
                [("box", "+24 V"), ("button", "lamp button"),
                 ("box", "EL1008, slave 8, input 4 (lcec.0.8.din-3)")],
                [("box", "EL2008, slave 6, output 8 (lcec.0.6.dout-7)"), ("lamp", "white", "work lamp"),
                 ("box", "0 V")],
            ]),
        ],
        "notes": [
            "lcec counts from 0: din-3 is the terminal's input 4, dout-7 its output 8.",
            "Slave numbers follow ethercat-conf.xml (idx=\"8\", idx=\"6\").",
        ],
    },
    "estop_chain": {
        "title": "E-stop chain: the hard-wired chain read by an EtherCAT input",
        "panels": [
            ("24 V field wiring (the machine's terminals)", [
                [("box", "+24 V"), ("nc", "E-stop button (NC)"), ("nc", "more NC contacts"),
                 ("box", "EL1008, slave 5, input 7 (lcec.0.5.din-6)")],
            ]),
        ],
        "notes": [
            "Normally closed contacts in series: any open contact or a cut wire reads as E-stop.",
            "This input only tells LinuxCNC. The E-stop itself must cut the drives' power or STO in hardware.",
        ],
    },
}


WIRING_SUBTITLE = "Wiring, left to right: each line is one wire run (tools/make_hal_example_diagrams.py)."


def _part_w(part):
    kind = part[0]
    label = part[-1]
    if kind == "box":
        return text_w(label) + 2 * PAD
    return max(60.0, text_w(label, 11) + 8)


def _draw_part(part, x, y, out):
    """Draws `part` from x, its wire centre at y; returns its right end."""
    kind = part[0]
    w = _part_w(part)
    if kind == "box":
        out.append(f'<rect x="{x:.1f}" y="{y - 13:.1f}" width="{w:.1f}" height="26" rx="5" '
                   f'fill="{CARD}" stroke="{EDGE}"/>')
        out.append(f'<text x="{x + w / 2:.1f}" y="{y + 4:.1f}" font-size="12" fill="{INK}" '
                   f'text-anchor="middle">{escape(part[1])}</text>')
        return x + w
    mid = x + w / 2
    out.append(f'<line x1="{x:.1f}" y1="{y}" x2="{mid - 18:.1f}" y2="{y}" stroke="{INK}" stroke-width="1.6"/>')
    out.append(f'<line x1="{mid + 18:.1f}" y1="{y}" x2="{x + w:.1f}" y2="{y}" stroke="{INK}" stroke-width="1.6"/>')
    if kind == "res":
        out.append(f'<rect x="{mid - 18:.1f}" y="{y - 6}" width="36" height="12" fill="{BG}" '
                   f'stroke="{INK}" stroke-width="1.6"/>')
    elif kind == "led":
        c = LED.get(part[1], MUTED)
        out.append(f'<line x1="{mid - 18:.1f}" y1="{y}" x2="{mid - 8:.1f}" y2="{y}" stroke="{INK}" stroke-width="1.6"/>')
        out.append(f'<path d="M{mid - 8:.1f},{y - 9} L{mid - 8:.1f},{y + 9} L{mid + 8:.1f},{y} Z" fill="{c}" '
                   f'stroke="{INK}" stroke-width="1.4"/>')
        out.append(f'<line x1="{mid + 8:.1f}" y1="{y - 9}" x2="{mid + 8:.1f}" y2="{y + 9}" stroke="{INK}" stroke-width="1.6"/>')
        out.append(f'<line x1="{mid + 8:.1f}" y1="{y}" x2="{mid + 18:.1f}" y2="{y}" stroke="{INK}" stroke-width="1.6"/>')
        out.append(f'<text x="{mid - 14:.1f}" y="{y + 22}" font-size="9" fill="{MUTED}">+ long</text>')
    elif kind == "button":
        out.append(f'<circle cx="{mid - 16:.1f}" cy="{y}" r="2.5" fill="{INK}"/>')
        out.append(f'<circle cx="{mid + 16:.1f}" cy="{y}" r="2.5" fill="{INK}"/>')
        out.append(f'<line x1="{mid - 18:.1f}" y1="{y - 8}" x2="{mid + 18:.1f}" y2="{y - 8}" stroke="{INK}" stroke-width="1.8"/>')
        out.append(f'<line x1="{mid:.1f}" y1="{y - 8}" x2="{mid:.1f}" y2="{y - 16}" stroke="{INK}" stroke-width="1.8"/>')
    elif kind == "nc":
        out.append(f'<circle cx="{mid - 16:.1f}" cy="{y}" r="2.5" fill="{INK}"/>')
        out.append(f'<circle cx="{mid + 16:.1f}" cy="{y}" r="2.5" fill="{INK}"/>')
        out.append(f'<line x1="{mid - 18:.1f}" y1="{y + 3}" x2="{mid + 18:.1f}" y2="{y + 3}" stroke="{INK}" stroke-width="1.8"/>')
        out.append(f'<line x1="{mid:.1f}" y1="{y + 3}" x2="{mid:.1f}" y2="{y - 12}" stroke="{INK}" stroke-width="1.8"/>')
    elif kind == "lamp":
        c = LED.get(part[1], MUTED)
        out.append(f'<circle cx="{mid:.1f}" cy="{y}" r="11" fill="{c}" stroke="{INK}" stroke-width="1.6"/>')
        out.append(f'<path d="M{mid - 7.8:.1f},{y - 7.8} L{mid + 7.8:.1f},{y + 7.8} M{mid - 7.8:.1f},{y + 7.8} '
                   f'L{mid + 7.8:.1f},{y - 7.8}" stroke="{INK}" stroke-width="1.4"/>')
    label = part[-1]
    out.append(f'<text x="{mid:.1f}" y="{y - 20}" font-size="11" fill="{INK}" text-anchor="middle">'
               f'{escape(label)}</text>')
    return x + w


def wiring_svg(spec):
    left, gap = 30.0, 26.0
    out, y, width = [], 92.0, 560.0
    for title, rows in spec["panels"]:
        out.append(f'<text x="{left}" y="{y:.1f}" font-size="14" font-weight="bold" fill="{INK}">{escape(title)}</text>')
        y += 46
        for row in rows:
            x = left
            for i, part in enumerate(row):
                if i:
                    out.append(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x + gap:.1f}" y2="{y:.1f}" '
                               f'stroke="{INK}" stroke-width="1.6"/>')
                    x += gap
                x = _draw_part(part, x, y, out)
            width = max(width, x + 40)
            y += 56
        y += 14
    for note in spec.get("notes", ()):
        out.append(f'<text x="{left}" y="{y:.1f}" font-size="12" fill="{MUTED}">• {escape(note)}</text>')
        width = max(width, left + text_w(note) + 40)
        y += 20
    width = max(width, left + text_w(spec["title"], 18) * 1.12 + 40, left + text_w(WIRING_SUBTITLE) + 40)
    head = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{y + 20:.0f}" '
            f'viewBox="0 0 {width:.0f} {y + 20:.0f}" font-family="{FONT}">',
            f'<rect width="100%" height="100%" fill="{BG}"/>',
            f'<text x="{left}" y="32" font-size="18" font-weight="bold" fill="{INK}">{escape(spec["title"])}</text>',
            f'<text x="{left}" y="50" font-size="12" fill="{MUTED}">{escape(WIRING_SUBTITLE)}</text>']
    return "\n".join(head + out + ["</svg>"]) + "\n"


# -- main --------------------------------------------------------------------

def write_atomic(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def make(name):
    folder = EXAMPLES / name
    hal = folder / f"{name}.hal"
    if not hal.is_file():
        raise SystemExit(f"no {hal.relative_to(ROOT)}")
    g, index = read_example(hal)
    write_atomic(folder / "graph.svg", graph_svg(g, pick(g, index), f"{name}.hal"))
    written = ["graph.svg"]
    if name in WIRING:
        write_atomic(folder / "wiring.svg", wiring_svg(WIRING[name]))
        written.append("wiring.svg")
    print(f"{folder.relative_to(ROOT)}: {', '.join(written)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="example folders (default: all)")
    args = parser.parse_args()
    names = args.names or sorted(p.name for p in EXAMPLES.iterdir() if (p / f"{p.name}.hal").is_file())
    for name in names:
        if not hal_graph.valid_file_name(f"{name}.hal"):
            raise SystemExit(f"not an example name: {name}")
        make(name)


if __name__ == "__main__":
    main()

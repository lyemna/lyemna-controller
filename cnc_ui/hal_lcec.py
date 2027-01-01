# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Every HAL pin an EtherCAT configuration makes (no Qt).

`loadusr -W lcec_conf ethercat-conf.xml` tells the lcec driver which
terminals sit on the bus; each makes its pins whether a HAL file uses
them or not (an EL1008: din-0 ... din-7 and their -not). lcec_pins()
reads that file so the HAL page knows all of them without a running HAL:
the HAL tree's All view, Add to graph, and true types and directions for
the pins the files use.

Pin names follow the lcec driver (linuxcnc-ethercat): lcec.<master>.<slave
name or index>.<pin>; generic slaves (drives) make one pin per
<pdoEntry halPin=...>, an output PDO (syncManager dir="out") being a HAL
input. Terminals this table doesn't know make only the slave state pins.
"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_XML_BYTES = 1_000_000
_HAL_TYPES = ("bit", "float", "s32", "u32", "s64", "u64")
_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:+\-]{0,60}$")

# Channels of the Beckhoff terminals lcec drives (the driver's own list).
_CHANNELS = {
    "EL1002": 2, "EL1004": 4, "EL1008": 8, "EL1012": 2, "EL1014": 4, "EL1018": 8, "EL1024": 4,
    "EL1034": 4, "EL1084": 4, "EL1088": 8, "EL1094": 4, "EL1098": 8, "EL1104": 4, "EL1114": 4,
    "EL1124": 4, "EL1134": 4, "EL1144": 4, "EL1808": 8, "EL1809": 16, "EL1819": 16,
    "EL2002": 2, "EL2004": 4, "EL2008": 8, "EL2022": 2, "EL2024": 4, "EL2032": 2, "EL2034": 4,
    "EL2042": 2, "EL2084": 4, "EL2088": 8, "EL2124": 4, "EL2612": 2, "EL2622": 2, "EL2634": 4,
    "EL2808": 8, "EL2809": 16, "EL2798": 8,
    "EL3001": 1, "EL3002": 2, "EL3004": 4, "EL3008": 8, "EL3011": 1, "EL3012": 2, "EL3014": 4,
    "EL3021": 1, "EL3022": 2, "EL3024": 4, "EL3041": 1, "EL3042": 2, "EL3044": 4, "EL3048": 8,
    "EL3051": 1, "EL3052": 2, "EL3054": 4, "EL3058": 8, "EL3061": 1, "EL3062": 2, "EL3064": 4,
    "EL3068": 8, "EL3101": 1, "EL3102": 2, "EL3104": 4, "EL3111": 1, "EL3112": 2, "EL3114": 4,
    "EL3121": 1, "EL3122": 2, "EL3124": 4, "EL3141": 1, "EL3142": 2, "EL3144": 4, "EL3151": 1,
    "EL3152": 2, "EL3154": 4, "EL3161": 1, "EL3162": 2, "EL3164": 4,
    "EL4001": 1, "EL4002": 2, "EL4004": 4, "EL4008": 8, "EL4011": 1, "EL4012": 2, "EL4014": 4,
    "EL4018": 8, "EL4021": 1, "EL4022": 2, "EL4024": 4, "EL4028": 8, "EL4031": 1, "EL4032": 2,
    "EL4034": 4, "EL4038": 8, "EL4102": 2, "EL4104": 4, "EL4112": 2, "EL4122": 2, "EL4132": 2,
}

_SLAVE_PINS = (("slave-online", "bit", "out"), ("slave-oper", "bit", "out"),
               ("slave-state-init", "bit", "out"), ("slave-state-preop", "bit", "out"),
               ("slave-state-safeop", "bit", "out"), ("slave-state-op", "bit", "out"))
_MASTER_PINS = (("slaves-responding", "u32", "out"), ("state-init", "bit", "out"),
                ("state-preop", "bit", "out"), ("state-safeop", "bit", "out"),
                ("state-op", "bit", "out"), ("link-up", "bit", "out"), ("all-op", "bit", "out"))


def _channel_pins(kind, count):
    pins = []
    for n in range(count):
        if kind == "EL1":
            pins += [(f"din-{n}", "bit", "out"), (f"din-{n}-not", "bit", "out")]
        elif kind == "EL2":
            pins += [(f"dout-{n}", "bit", "in")]
        elif kind == "EL3":
            pins += [(f"ain-{n}-val", "float", "out"), (f"ain-{n}-raw", "s32", "out"),
                     (f"ain-{n}-error", "bit", "out"), (f"ain-{n}-overrange", "bit", "out"),
                     (f"ain-{n}-underrange", "bit", "out"), (f"ain-{n}-sync-err", "bit", "out"),
                     (f"ain-{n}-scale", "float", "in"), (f"ain-{n}-bias", "float", "in")]
        elif kind == "EL4":
            pins += [(f"aout-{n}-value", "float", "in"), (f"aout-{n}-enable", "bit", "in"),
                     (f"aout-{n}-absmode", "bit", "in"), (f"aout-{n}-scale", "float", "in"),
                     (f"aout-{n}-offset", "float", "in"), (f"aout-{n}-min-dc", "float", "in"),
                     (f"aout-{n}-max-dc", "float", "in"), (f"aout-{n}-curr-dc", "float", "out"),
                     (f"aout-{n}-raw", "s32", "out")]
    return pins


def terminal_pins(kind):
    """[(pin, type, dir)] of a terminal type's channels (no state pins)."""
    kind = str(kind).upper()
    count = _CHANNELS.get(kind)
    if count is None:
        return []
    return _channel_pins(kind[:3], count)


def lcec_pins(path):
    """{full pin name: (type, dir)} of every pin the lcec configuration at
    `path` makes. Raises ValueError for a file that can't be read."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_XML_BYTES:
            raise ValueError(f"{path.name} is too big")
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ValueError(f"can't read {path.name}: {exc.strerror or exc}") from None
    # No entity tricks in a hand-written config (and none expanded here).
    if "<!ENTITY" in text or "<!DOCTYPE" in text:
        raise ValueError(f"{path.name} declares entities; not read")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"{path.name}: {exc}") from None
    pins = {}
    masters = [root] if root.tag == "master" else root.findall("master")
    for m_pos, master in enumerate(masters):
        m = master.get("idx", str(m_pos))
        if not m.isdigit():
            continue
        for name, kind, direction in _MASTER_PINS:
            pins[f"lcec.{m}.{name}"] = (kind, direction)
        for s_pos, slave in enumerate(master.findall("slave")):
            label = slave.get("name") or slave.get("idx", str(s_pos))
            if not _NAME.match(label):
                continue
            prefix = f"lcec.{m}.{label}."
            for name, kind, direction in _SLAVE_PINS:
                pins[prefix + name] = (kind, direction)
            for name, kind, direction in terminal_pins(slave.get("type", "")):
                pins[prefix + name] = (kind, direction)
            if slave.get("type", "").lower() == "generic":
                for sync in slave.findall("syncManager"):
                    direction = "in" if sync.get("dir") == "out" else "out"
                    for entry in sync.iter("pdoEntry"):
                        name, kind = entry.get("halPin"), entry.get("halType", "")
                        if name and _NAME.match(name) and kind in _HAL_TYPES:
                            pins[prefix + name] = (kind, direction)
    return pins

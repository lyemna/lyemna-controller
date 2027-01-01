# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""What is on the EtherCAT bus, for the wizard's Connection step (no Qt):
`ethercat slaves -v` (the IgH master's tool) read, nothing written. It
only lists the slaves; it changes no state on the bus, so it is safe
with the machine powered.

Beckhoff terminals (vendor 0x2) become terminals by their type (EL1008);
any other slave is taken as a drive (a generic CiA402 slave, by its
vendor and product ids)."""

import re
import shutil
import subprocess

TIMEOUT_S = 5
MAX_OUTPUT = 200_000
BECKHOFF = "0x00000002"
_HEADER = re.compile(r"^=== Master (\d+), Slave (\d+) ")
_VENDOR = re.compile(r"^\s*Vendor Id:\s*(0x[0-9a-fA-F]+)")
_PRODUCT = re.compile(r"^\s*Product code:\s*(0x[0-9a-fA-F]+)")
_NAME = re.compile(r"^\s*(?:Device name|Name|Order number):\s*(.+?)\s*$")
_TYPE = re.compile(r"\b(E[LKP][0-9]{4}(?:-[0-9]{4})?)\b")


class ScanError(RuntimeError):
    """The bus couldn't be read (no master, no rights...), with why."""


def parse(text):
    """([drives], [terminals]) from `ethercat slaves -v` output; master 0 only."""
    slaves = []
    current = None
    for line in text.splitlines()[:20000]:
        m = _HEADER.match(line)
        if m:
            current = None
            if m.group(1) == "0" and int(m.group(2)) < 64:
                current = {"slave": int(m.group(2)), "vid": "", "pid": "", "names": []}
                slaves.append(current)
            continue
        if current is None:
            continue
        for pattern, key in ((_VENDOR, "vid"), (_PRODUCT, "pid")):
            m = pattern.match(line)
            if m and not current[key]:
                current[key] = "0x" + m.group(1)[2:].lower().zfill(8)[-8:]
        m = _NAME.match(line)
        if m:
            current["names"].append(m.group(1)[:80])
    drives, terminals = [], []
    for s in slaves:
        kind = next((t.group(1) for n in s["names"] for t in [_TYPE.search(n)] if t), "")
        if s["vid"] == BECKHOFF and kind:
            terminals.append({"slave": s["slave"], "type": kind})
        elif s["vid"] and s["pid"]:
            name = re.sub(r"[^A-Za-z0-9 _.-]", "", s["names"][0] if s["names"] else "")[:60]
            drives.append({"slave": s["slave"], "vid": s["vid"], "pid": s["pid"], "name": name})
    return drives, terminals


def scan():
    """parse() of the live bus. Raises ScanError."""
    tool = shutil.which("ethercat")
    if tool is None:
        raise ScanError("The EtherCAT master's `ethercat` tool is not installed here.")
    try:
        result = subprocess.run([tool, "slaves", "-v"], capture_output=True, text=True,  # noqa: S603
                                timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScanError(f"`ethercat slaves` did not answer: {exc}") from None
    if result.returncode != 0:
        why = (result.stderr or result.stdout).strip().splitlines()
        raise ScanError(why[-1][:200] if why else f"`ethercat slaves` failed ({result.returncode}).")
    drives, terminals = parse(result.stdout[:MAX_OUTPUT])
    if not drives and not terminals:
        raise ScanError("No slave answered: is the bus cable in, and the drives powered?")
    return drives, terminals

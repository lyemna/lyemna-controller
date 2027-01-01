# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""LinuxCNC tool table ([EMCIO] TOOL_TABLE): read, edit and write it.

One line per tool, e.g. ``T1 P1 D3.175 Z+12.500 ;Single flute 1/8" bit``.
Only tool number, pocket, diameter, length (Z) and the comment are edited
here; any other fields on a line (X, Y, I, J, Q, ...) are kept as they are
so a save never drops data LinuxCNC or another tool wrote.
"""

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtCore import QObject, Signal

_KNOWN_FIELDS = set("TPXYZABCUVWDIJQ")


@dataclass
class Tool:
    number: int
    pocket: int
    diameter: float = 0.0
    z_offset: float = 0.0
    comment: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def name(self):
        return self.comment or f"Tool {self.number}"


def parse_line(line):
    """A Tool from one table line, or None for a blank/comment-only line."""
    body, _, comment = line.partition(";")
    words = body.split()
    if not words:
        return None
    values = {}
    for word in words:
        letter, value = word[0].upper(), word[1:]
        if letter not in _KNOWN_FIELDS or not value:
            continue
        values[letter] = value
    if "T" not in values:
        return None
    try:
        number = int(float(values.pop("T")))
        pocket = int(float(values.pop("P", number)))
        diameter = float(values.pop("D", 0.0))
        z_offset = float(values.pop("Z", 0.0))
    except ValueError:
        return None
    return Tool(number, pocket, diameter, z_offset, comment.strip(), values)


def format_line(tool):
    parts = [f"T{tool.number}", f"P{tool.pocket}"]
    for letter, value in tool.extra.items():
        parts.append(f"{letter}{value}")
    parts.append(f"D{tool.diameter:.4f}")
    parts.append(f"Z{tool.z_offset:+.4f}")
    line = " ".join(parts)
    return f"{line} ;{tool.comment}" if tool.comment else line


class ToolTable(QObject):
    """The machine's tool table, shared by every view of it. `changed` is
    emitted after load() and replace()."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._path = None
        self._tools = []

    @property
    def path(self):
        return self._path

    def set_path(self, path):
        self._path = Path(path) if path else None
        self.load()

    def tools(self):
        return [replace(t, extra=dict(t.extra)) for t in self._tools]

    def tool(self, number):
        return next((t for t in self._tools if t.number == number), None)

    def load(self):
        tools = []
        if self._path is not None and self._path.exists():
            text = self._path.read_text(encoding="utf-8", errors="ignore")
            tools = [t for t in map(parse_line, text.splitlines()) if t is not None]
        self._tools = sorted(tools, key=lambda t: t.number)
        self.changed.emit()

    def replace(self, tools):
        """Validate, write the whole table, then emit `changed`. Raises
        ValueError (message for the user) when invalid or there's no file."""
        if self._path is None:
            raise ValueError(
                "No tool table file: set [EMCIO] TOOL_TABLE in the machine's ini."
            )
        numbers = [t.number for t in tools]
        if any(n <= 0 for n in numbers):
            raise ValueError("Tool numbers must be 1 or more.")
        duplicates = sorted({n for n in numbers if numbers.count(n) > 1})
        if duplicates:
            raise ValueError(f"Tool number used more than once: {', '.join(map(str, duplicates))}.")
        # The pocket is the tool's rack pocket (see atc): two tools in one
        # pocket would collide in the rack.
        pockets = [t.pocket for t in tools]
        duplicates = sorted({p for p in pockets if pockets.count(p) > 1})
        if duplicates:
            raise ValueError(f"Pocket used by more than one tool: {', '.join(map(str, duplicates))}.")
        for t in tools:
            if ";" in t.comment or "\n" in t.comment:
                raise ValueError(f"Tool {t.number}: the name can't contain ';' or a line break.")

        tools = sorted(tools, key=lambda t: t.number)
        text = "".join(format_line(t) + "\n" for t in tools)
        if self._path.exists():
            backup = self._path.with_name(self._path.name + ".bak")
            backup.write_bytes(self._path.read_bytes())
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self._path)

        self._tools = [replace(t, extra=dict(t.extra)) for t in tools]
        self.changed.emit()

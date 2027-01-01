# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Startup G-code (Help page > Startup G-code): setup lines the controller
sends by MDI each time the machine is switched on and homed, e.g.
"G21 G17 G90 G40 G49 G80 G94 G54", so a program never starts from a mode
the last one left behind.

No Qt here, so it can be tested. The store (startup_gcode_store.py) loads
and saves `startup_gcode_settings.json` next to the ini and runs the lines.

Safety: the lines run without a confirmation, so only codes that set a
mode are accepted - nothing that moves an axis, turns the spindle or
coolant on, changes a tool, calls a subroutine or computes a value. Every
line is checked when it is saved and again when the file is read; a file
that fails the check is not run (the feature switches off and says why).
"""

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

SETTINGS_FILE = "startup_gcode_settings.json"
MAX_LINES = 20
MAX_LINE_LENGTH = 120

# Modal setup codes only. Values as written after "G" (G59.1 -> "59.1").
ALLOWED_G = {
    "17", "18", "19",             # plane
    "20", "21",                   # units
    "40",                         # cutter compensation off
    "43", "49",                   # tool length offset on (current tool) / off
    "54", "55", "56", "57", "58", "59", "59.1", "59.2", "59.3",   # work offset
    "61", "61.1", "64",           # path control
    "80",                         # cancel canned cycle
    "90", "91", "90.1", "91.1",   # distance modes
    "93", "94", "95",             # feed mode
    "97",                         # spindle RPM mode (no speed change)
}
# "Off" codes and override enable: none starts anything.
ALLOWED_M = {"5", "9", "48"}
# F (feed rate), P/Q (G64 tolerances), H (G43 tool number). No axis words,
# no S (speed), T (tool), D, R, I/J/K, L, E, N/O (program flow).
ALLOWED_VALUE_WORDS = {"F", "P", "Q", "H"}

_WORD = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
_COMMENT = re.compile(r"\([^()]*\)")

_WHY = {
    "G": "only setup codes (plane, units, offsets, modes) are allowed",
    "M": "only M5, M9 and M48 are allowed: nothing that starts the spindle, coolant or a tool change",
    "X": "no moves in the startup G-code", "Y": "no moves in the startup G-code",
    "Z": "no moves in the startup G-code", "A": "no moves in the startup G-code",
    "B": "no moves in the startup G-code", "C": "no moves in the startup G-code",
    "U": "no moves in the startup G-code", "V": "no moves in the startup G-code",
    "W": "no moves in the startup G-code",
    "S": "no spindle speed in the startup G-code",
    "T": "no tool selection in the startup G-code",
}


def _fmt_number(text):
    # "054" -> "54", "59.10" -> "59.1", "21." -> "21"
    number = float(text)
    return f"{number:g}"


def check_line(line):
    """`line` cleaned up (upper case, single spaces, comments kept), or
    ValueError with the reason for the operator."""
    if len(line) > MAX_LINE_LENGTH:
        raise ValueError(f"longer than {MAX_LINE_LENGTH} characters")
    if not line.isascii() or any(ord(c) < 32 for c in line):
        raise ValueError("only plain letters, digits and spaces")
    code, _sep, _tail = line.partition(";")
    code = _COMMENT.sub(" ", code)
    if "(" in code or ")" in code:
        raise ValueError("unclosed comment")
    code = code.strip().upper()
    if not code:
        return line.strip()  # a comment-only line
    if any(c in code for c in "#[]<>=*/"):
        raise ValueError("no parameters, expressions or subroutines")
    pos = 0
    words = []
    for match in _WORD.finditer(code):
        if code[pos:match.start()].strip():
            raise ValueError(f"cannot read \"{code[pos:match.start()].strip()}\"")
        pos = match.end()
        words.append((match.group(1), match.group(2)))
    if code[pos:].strip():
        raise ValueError(f"cannot read \"{code[pos:].strip()}\"")
    letters = {letter for letter, _v in words}
    for letter, value in words:
        if letter == "G":
            if _fmt_number(value) not in ALLOWED_G:
                raise ValueError(f"G{_fmt_number(value)}: {_WHY['G']}")
        elif letter == "M":
            if _fmt_number(value) not in ALLOWED_M:
                raise ValueError(f"M{_fmt_number(value)}: {_WHY['M']}")
        elif letter not in ALLOWED_VALUE_WORDS:
            raise ValueError(f"{letter}{value}: {_WHY.get(letter, 'this word is not allowed here')}")
    g_codes = {_fmt_number(v) for letter, v in words if letter == "G"}
    if letters & {"P", "Q"} and "64" not in g_codes:
        raise ValueError("P and Q are only allowed with G64")
    if "H" in letters and "43" not in g_codes:
        raise ValueError("H is only allowed with G43")
    if "F" in letters and float(next(v for letter, v in words if letter == "F")) <= 0:
        raise ValueError("F must be more than 0")
    # As typed (comments too): every word in it passed the check above.
    return line.strip()


def check_text(text):
    """The non-empty lines of `text`, each checked; ValueError naming the
    first bad line."""
    lines = [line for line in (text or "").splitlines() if line.strip()]
    if len(lines) > MAX_LINES:
        raise ValueError(f"At most {MAX_LINES} lines.")
    checked = []
    for number, line in enumerate(lines, start=1):
        try:
            checked.append(check_line(line))
        except ValueError as exc:
            raise ValueError(f"Line {number} \"{line.strip()[:40]}\": {exc}.") from None
    return checked


def mdi_lines(lines):
    """The lines to send: comment-only lines dropped."""
    return [line for line in lines if _COMMENT.sub("", line.partition(";")[0]).strip()]


@dataclass(frozen=True)
class StartupGcode:
    enabled: bool = True
    lines: tuple = field(default_factory=tuple)

    def validated(self):
        if not isinstance(self.enabled, bool):
            raise ValueError("\"enabled\" must be true or false")
        if not isinstance(self.lines, (tuple, list)) or not all(isinstance(x, str) for x in self.lines):
            raise ValueError("\"lines\" must be a list of text lines")
        return StartupGcode(self.enabled, tuple(check_text("\n".join(self.lines))))


def load(path):
    """(StartupGcode, problem or None). A missing file is the default
    (on, no lines). A bad file comes back switched off, so nothing runs
    that the operator didn't check."""
    path = Path(path)
    if not path.exists():
        return StartupGcode(), None
    try:
        if path.stat().st_size > 64 * 1024:
            raise ValueError("file too big")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a settings object")
        settings = StartupGcode(data.get("enabled", True), tuple(data.get("lines", ()))).validated()
        return settings, None
    except (OSError, ValueError, TypeError) as exc:
        return StartupGcode(enabled=False), (
            f"{path.name}: {exc} - the startup G-code is off until you fix it (Help > Startup G-code)")


def save(path, settings):
    settings = settings.validated()
    text = json.dumps({"enabled": settings.enabled, "lines": list(settings.lines)}, indent=2) + "\n"
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return settings

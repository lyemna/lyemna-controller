# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Macros (Program page > Macros): named G-code snippets the operator
writes, saves and runs, e.g. "find the hole centre" or "park the gantry".

No Qt here, so it can be tested. The store (macro_store.py) keeps the one
copy and runs them.

- Saved in `macros.json` next to the ini (written atomically; a file that
  can't be read is kept aside as macros.json.bad, never overwritten).
- Each macro is also written as a LinuxCNC subroutine,
  `<SUBROUTINE_PATH>/lyemna_macro_<id>.ngc`, and run by MDI as
  `o<lyemna_macro_<id>> call`: loops, ifs and parameters work as in a
  program, and a program can call a macro the same way. The
  `o<...> sub` line is the file's first line, so its offset never changes
  (LinuxCNC caches where a subroutine starts). These files are generated:
  never edit them by hand.

Checks: plain printable ASCII, limited sizes, no subroutine definition of
its own (the file is one), no M2 / M30 / M60 (they end or pause the
program the macro runs in) and no `%`.
"""

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

SETTINGS_FILE = "macros.json"
FILE_PREFIX = "lyemna_macro_"
MIN_ID, MAX_ID = 1, 99999
FIRST_ID = 9001             # new macros count up from here
MAX_MACROS = 200
MAX_NAME = 40
MAX_DESCRIPTION = 120
MAX_LINES = 2000
MAX_LINE_LENGTH = 255
MAX_FILE_BYTES = 2 * 1024 * 1024

_COMMENT = re.compile(r"\([^)]*\)|;.*")
_O_KEYWORD = re.compile(r"^\s*(?:N\s*\d+\s*)?O\s*(?:<[^>]*>|\d+)\s*(SUB|ENDSUB)\b", re.I)
# M2 / M30 / M60 as words: also packed ("G0M2"), but not M200 and not a
# name's letters ("#<m2x>", "SQRTM2" can't occur as G-code words).
_ENDING_M = re.compile(r"(?<![A-Z<_])M\s*0*(2|30|60)(?![\d.])", re.I)


@dataclass(frozen=True)
class Macro:
    id: int
    name: str
    description: str = ""
    code: str = ""

    @property
    def label(self):
        return f"P{self.id}"

    @property
    def subroutine(self):
        return f"{FILE_PREFIX}{self.id}"

    @property
    def call_line(self):
        return f"o<{self.subroutine}> call"

    @property
    def file_name(self):
        return f"{self.subroutine}.ngc"


def _check_text(value, what, limit, single_line=True):
    if not isinstance(value, str):
        raise ValueError(f"{what} must be text")
    value = value.strip() if single_line else value
    if len(value) > limit:
        raise ValueError(f"{what} is longer than {limit} characters")
    allowed_controls = "" if single_line else "\n\t"
    if not value.isascii() or any(ord(c) < 32 and c not in allowed_controls for c in value) \
            or "\x7f" in value:
        raise ValueError(f"{what}: only plain letters, digits and signs")
    return value


def check_code(code):
    """The G-code cleaned up (trailing spaces, \\r) or ValueError naming the
    first bad line."""
    code = _check_text(code.replace("\r\n", "\n").replace("\r", "\n"), "G-code",
                       MAX_LINES * (MAX_LINE_LENGTH + 1), single_line=False)
    lines = [line.rstrip() for line in code.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) > MAX_LINES:
        raise ValueError(f"at most {MAX_LINES} lines of G-code")
    if not any(_COMMENT.sub("", line).strip() for line in lines):
        raise ValueError("the G-code is empty")
    for number, line in enumerate(lines, start=1):
        if len(line) > MAX_LINE_LENGTH:
            raise ValueError(f"line {number} is longer than {MAX_LINE_LENGTH} characters")
        code_part = _COMMENT.sub(" ", line)
        if code_part.strip() == "%":
            raise ValueError(f"line {number}: no % in a macro")
        if _O_KEYWORD.match(code_part):
            raise ValueError(f"line {number}: a macro can't define a subroutine (it is one)")
        if _ENDING_M.search(code_part):
            raise ValueError(f"line {number}: no M2, M30 or M60 in a macro (it would end the program)")
    return "\n".join(lines)


def check_macro(macro):
    """A validated copy of `macro`, or ValueError with the reason."""
    if isinstance(macro.id, bool) or not isinstance(macro.id, int) or not MIN_ID <= macro.id <= MAX_ID:
        raise ValueError(f"the ID must be a number from {MIN_ID} to {MAX_ID}")
    name = _check_text(macro.name, "The name", MAX_NAME)
    if not name:
        raise ValueError("the macro needs a name")
    description = _check_text(macro.description, "The description", MAX_DESCRIPTION)
    return Macro(macro.id, name, description, check_code(macro.code))


def mdi_lines(code):
    """The macro's lines that do something (blank and comment-only lines
    dropped), for the simulation, which sends them one by one."""
    return [line.strip() for line in code.splitlines() if _COMMENT.sub("", line).strip()]


def next_id(macros):
    used = {m.id for m in macros}
    candidate = max([FIRST_ID - 1, *used]) + 1
    if candidate <= MAX_ID:
        return candidate
    return next((i for i in range(MIN_ID, MAX_ID + 1) if i not in used), None)


def _comment_safe(text):
    # Parentheses would end the comment early.
    return text.replace("(", "[").replace(")", "]")


def subroutine_text(macro):
    """The generated .ngc: the `sub` line first (fixed offset), then a
    header, the code and `endsub`."""
    lines = [
        f"o<{macro.subroutine}> sub",
        f"(Macro {macro.label}: {_comment_safe(macro.name)})",
    ]
    if macro.description:
        lines.append(f"({_comment_safe(macro.description)})")
    lines += [
        "(Generated by the Macros tab from macros.json - do not edit by hand)",
        macro.code,
        f"o<{macro.subroutine}> endsub",
        "M2",
    ]
    return "\n".join(lines) + "\n"


# -- files ------------------------------------------------------------------

def _write_atomic(path, text):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="ascii", newline="\n") as handle:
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


def load(path):
    """(macros, problem or None). A missing file is no macros. A file that
    can't be read is renamed to macros.json.bad (so a later save can't
    overwrite the operator's macros) and reported."""
    path = Path(path)
    if not path.exists():
        return [], None
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("file too big")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("macros"), list):
            raise ValueError("not a macros file")
        if len(data["macros"]) > MAX_MACROS:
            raise ValueError(f"more than {MAX_MACROS} macros")
        macros, seen = [], set()
        for item in data["macros"]:
            if not isinstance(item, dict):
                raise ValueError("a macro is not an object")
            macro = check_macro(Macro(item.get("id"), item.get("name", ""),
                                      item.get("description", ""), item.get("code", "")))
            if macro.id in seen:
                raise ValueError(f"ID {macro.id} is used twice")
            seen.add(macro.id)
            macros.append(macro)
        return sorted(macros, key=lambda m: m.id), None
    except (OSError, ValueError, TypeError) as exc:
        bad = path.with_name(path.name + ".bad")
        try:
            os.replace(path, bad)
            kept = f" It was kept as {bad.name}."
        except OSError:
            kept = ""
        return [], f"{path.name}: {exc} - no macros loaded.{kept}"


def save(path, macros):
    macros = sorted((check_macro(m) for m in macros), key=lambda m: m.id)
    if len({m.id for m in macros}) != len(macros):
        raise ValueError("two macros have the same ID")
    if len(macros) > MAX_MACROS:
        raise ValueError(f"at most {MAX_MACROS} macros")
    data = {"macros": [{"id": m.id, "name": m.name, "description": m.description,
                        "code": m.code} for m in macros]}
    _write_atomic(path, json.dumps(data, indent=2) + "\n")
    return macros


def write_subroutines(folder, macros):
    """Write every macro's .ngc into `folder` and remove the generated
    files of macros that are gone. Only lyemna_macro_<digits>.ngc files are
    ever removed."""
    folder = Path(folder)
    wanted = {m.file_name for m in macros}
    for macro in macros:
        target = folder / macro.file_name
        text = subroutine_text(macro)
        try:
            if target.read_text(encoding="ascii") == text:
                continue
        except (OSError, UnicodeDecodeError):
            pass
        _write_atomic(target, text)
    for stale in folder.glob(f"{FILE_PREFIX}*.ngc"):
        if stale.name not in wanted and re.fullmatch(rf"{FILE_PREFIX}\d+\.ngc", stale.name):
            stale.unlink()

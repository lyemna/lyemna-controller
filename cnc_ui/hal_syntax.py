# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""HAL file syntax for the HAL section's text preview (no Qt, so it can be
tested): each line cut into coloured tokens, the lines that name a node or
signal, and the lines changed since the last save.

Colours are not chosen here: each category maps to a key of the theme's
G-code syntax palette (theme.SYNTAX_COLORS), so the HAL text reads like the
G-code editor in every theme (commands blue like G-codes, pins green like
axis words, signals purple, arrows pink, modules / threads orange, numbers,
comments muted)."""

import difflib
import re

# Category -> theme.SYNTAX_COLORS key.
CATEGORY_COLORS = {
    "command": "g_code",
    "arrow": "m_code",
    "signal": "speed",
    "pin": "word",
    "module": "tool",
    "thread": "tool",
    "ini": "feed",
    "option": "line_number",
    "number": "number",
    "comment": "comment",
}
BOLD = frozenset({"command"})
ITALIC = frozenset({"comment"})

# halcmd commands (man halcmd), as the first word of a line.
COMMANDS = frozenset({
    "loadrt", "loadusr", "unloadrt", "unloadusr", "unload", "waitusr", "addf", "delf",
    "net", "setp", "sets", "getp", "gets", "ptype", "stype", "newsig", "delsig",
    "linkps", "linksp", "linkpp", "unlinkp", "alias", "unalias", "lock", "unlock",
    "start", "stop", "show", "list", "save", "source", "status", "debug", "echo", "unecho",
    "newinst", "newcomp", "newpin", "ready", "print", "quit", "exit",
})
ARROWS = frozenset({"=>", "<=", "<=>"})
# Which word (after the command) is a signal / module / thread.
_SIGNAL_AT = {"net": 1, "sets": 1, "gets": 1, "stype": 1, "newsig": 1, "delsig": 1,
              "linksp": 1, "linkps": 2}
_MODULE_AT = {"loadrt": 1, "unloadrt": 1, "unloadusr": 1, "unload": 1, "waitusr": 1}
_THREAD_AT = {"addf": 2, "delf": 2}

_COMMENT = re.compile(r"(?:^|(?<=\s))#.*$")
_WORD = re.compile(r"\S+")
_INI_REF = re.compile(r"\[[^\]\s]+\][A-Za-z0-9_]+")
_NUMBER = re.compile(r"[-+]?(?:0x[0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)$")
_BOOL = frozenset({"true", "false", "TRUE", "FALSE", "True", "False"})
MAX_LINE = 4000             # longer lines are coloured up to here only


def _word_category(word, index, command):
    if word in ARROWS:
        return "arrow"
    if command:
        if _SIGNAL_AT.get(command) == index:
            return "signal"
        if _MODULE_AT.get(command) == index:
            return "module"
        if _THREAD_AT.get(command) == index:
            return "thread"
    if _NUMBER.match(word) or word in _BOOL:
        return "number"
    if "." in word:
        return "pin"
    return None


def tokens(line):
    """[(start, length, category)] of `line`: what to colour, in order.
    A category is a key of CATEGORY_COLORS; plain words are left out."""
    text = line[:MAX_LINE]
    out = []
    comment = _COMMENT.search(text)
    code = text[:comment.start()] if comment else text
    words = list(_WORD.finditer(code))
    command = None
    if words and words[0].group().lower() in COMMANDS:
        command = words[0].group().lower()
        out.append((words[0].start(), len(words[0].group()), "command"))
        words = words[1:]
    loadusr_program = command == "loadusr"
    for index, match in enumerate(words, start=1):
        word, start = match.group(), match.start()
        if command == "loadusr" and word.startswith("-"):
            out.append((start, len(word), "option"))     # -W, -Wn name...
            continue
        if loadusr_program and not word.startswith("-"):
            loadusr_program = False
            out.append((start, len(word), "module"))     # the program it starts
            continue
        refs = list(_INI_REF.finditer(word))
        if refs:
            for ref in refs:                              # [AXIS_X]MAX_LIMIT
                out.append((start + ref.start(), len(ref.group()), "ini"))
            continue
        key, eq, value = word.partition("=")
        if eq and key and command in ("loadrt", "loadusr"):
            out.append((start, len(key), "option"))       # count=2, names=a,b
            if _NUMBER.match(value):
                out.append((start + len(key) + 1, len(value), "number"))
            continue
        category = _word_category(word, index, command)
        if category:
            out.append((start, len(word), category))
    if comment:
        out.append((comment.start(), len(comment.group()), "comment"))
    return out


def _names_in(line):
    code = _COMMENT.sub("", line[:MAX_LINE])
    return code.split()


def lines_naming(lines, name, kind):
    """Indices of `lines` that name the selected thing: a signal (`kind`
    "signal"), a pin ("pin") or a node ("node": its pins `name.*`, its
    functions, or the signal of an Input / Output node, given as its
    signal name)."""
    if not name:
        return []
    out = []
    prefix = name + "."
    for i, line in enumerate(lines):
        words = _names_in(line)
        if kind == "node":
            hit = any(w == name or w.startswith(prefix) for w in words[1:])
        else:
            hit = name in words[1:]
        if hit:
            out.append(i)
    return out


def changed_lines(saved, now):
    """Indices of the lines of `now` that are new or changed compared with
    `saved` (what Save would write that the file on disk doesn't have)."""
    out = set()
    matcher = difflib.SequenceMatcher(None, saved, now, autojunk=False)
    for tag, _a0, _a1, b0, b1 in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            out.update(range(b0, b1))
    return out

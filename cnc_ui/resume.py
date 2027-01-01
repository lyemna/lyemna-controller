# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Start from line: what a program has set up by a given line, and the MDI
lines that put the machine in that state before LinuxCNC runs from it.

LinuxCNC's "run from line" reads the lines before the start line for
their modal state (units, G90/G91, work offset, F, S...) but throws away
what they would do: no motion, no spindle, no coolant, no tool change. On
its own the spindle would stay off and the first move would go straight
from wherever the tool stands. So before running, the controller sends a
resume sequence: lift to the home Z, change the tool if it isn't the one
the program has loaded by then, start the spindle and coolant, rapid over
the start point and feed down to it. The operator reviews the state and
the sequence in a dialog first (widgets/resume_dialog.py).

No Qt here, so it can be tested on its own. Reads the program text; the
start point comes from the preview (gcode_interp), which runs the real
interpreter, so arcs, canned cycles and G20 files are placed right.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

WORKSPACES = ("G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3")

# Upper bound on what's read of a program: a bigger file is refused rather
# than scanned for seconds on the Pi.
MAX_PROGRAM_LINES = 2_000_000

SPINDLE_DELAY_DEFAULT = 3.0   # seconds for the spindle to reach speed
SPINDLE_DELAY_MAX = 60.0
# Feed down from the home Z to the start point. Capped, because the
# program's F at the line can be a fast cutting feed and the tool feeds
# down through whatever the earlier lines left there.
APPROACH_FEED_DEFAULT = 500.0  # mm/min
APPROACH_FEED_MIN = 10.0
APPROACH_FEED_MAX = 5000.0
_MM_PER_INCH = 25.4

_COMMENT = re.compile(r"\([^)]*\)?|;.*")
_LINE_NUMBER = re.compile(r"^\s*N\s*\d+")
_NAME = re.compile(r"<[^>]*>")
# o<name> keyword / o123 keyword
_O_WORD = re.compile(r"^\s*O\s*(<[^>]*>|\d+)\s*([A-Z]+)")
_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)"
# A word: one letter, not part of a function name (SQRT[..], ATAN), then a
# number, a parameter or a one-level [expression].
_WORD = re.compile(
    r"(?<![A-Z])([A-Z])(?![A-Z])\s*(" + _NUMBER + r"|#\s*\d+|#<>|\[[^\[\]]*\])"
)
_BLOCK_OPEN = {"SUB": "ENDSUB", "IF": "ENDIF", "WHILE": "ENDWHILE", "DO": "WHILE",
               "REPEAT": "ENDREPEAT"}


class ResumeError(ValueError):
    """The program can't be started from that line."""


@dataclass
class ProgramState:
    """What the program has set up when it reaches `line`. None means the
    program hasn't set it by then (the machine's own state applies)."""

    line: int
    total_lines: int
    units: str | None = None          # "mm" (G21) or "inch" (G20)
    distance: str | None = None       # "G90" / "G91"
    plane: str | None = None          # "G17" / "G18" / "G19"
    workspace: str | None = None      # "G54".."G59.3"
    feed_mode: str | None = None      # "G93" / "G94" / "G95"
    feed: float | None = None         # F, in the program's units
    speed: float | None = None        # S, rpm
    spindle: int | None = None        # 1 = M3, -1 = M4, 0 = M5
    mist: bool | None = None
    flood: bool | None = None
    selected_tool: int | None = None  # last T word
    tool: int | None = None           # in the spindle after M6 / M61
    tool_length: str | None = None    # "G43", "G43.1", "G49"
    tool_length_h: int | None = None
    cutter_comp: str | None = None    # "G40" / "G41" / "G42"
    computed: set = field(default_factory=set)  # letters set from an expression
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def feed_mm(self):
        """F in mm/min, or None."""
        if self.feed is None:
            return None
        return self.feed * (_MM_PER_INCH if self.units == "inch" else 1.0)


def _code_of(raw):
    """Upper-case code of one line: no comments, no line number, names
    reduced to <> so a letter inside one is never taken for a word."""
    line = raw.strip()
    if line.startswith("/"):
        line = line[1:]
    line = _COMMENT.sub(" ", line).upper()
    line = _LINE_NUMBER.sub("", line)
    return line


def _o_word(code):
    match = _O_WORD.match(code)
    if not match:
        return None
    return match.group(1), match.group(2)


def _value(text):
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _g_code(value):
    """'43.1' style name of a G/M number: G43.1 -> '43.1', G1.0 -> '1'."""
    rounded = round(value, 1)
    return f"{rounded:g}"


def scan(lines, line):
    """ProgramState of `lines` (the program, one string per line) at the
    1-based `line`: everything before it applied, the line itself not.

    Unsupported cases land in .errors (the dialog then won't start), and
    doubtful ones in .warnings."""
    total = len(lines)
    if total > MAX_PROGRAM_LINES:
        raise ResumeError(f"The program has more than {MAX_PROGRAM_LINES} lines.")
    if isinstance(line, bool) or not isinstance(line, int) or not 1 <= line <= total:
        raise ResumeError(f"Line {line} is not in the program (1 to {total}).")
    state = ProgramState(line=line, total_lines=total)
    blocks = []         # open o-word blocks: (label, keyword)
    in_sub = 0
    conditional = False
    called = False

    for index in range(line - 1):
        code = _code_of(lines[index])
        if not code.strip() or code.strip() == "%":
            continue
        o_word = _o_word(code)
        if o_word is not None:
            label, keyword = o_word
            in_sub, conditional, called = _track_block(
                blocks, label, keyword, in_sub, conditional, called
            )
            continue
        if in_sub:
            continue  # a subroutine's body runs where it is called
        if code.lstrip().startswith("#"):
            continue  # parameter assignment
        _apply_line(state, code, index + 1)

    target = _code_of(lines[line - 1])
    if blocks or in_sub:
        state.errors.append(
            f"Line {line} is inside an o-word block (a subroutine, loop or if): "
            "start before the block or after its end."
        )
    if _o_word(target) is not None:
        state.errors.append(
            f"Line {line} is an o-word line: start at the line before or after it."
        )
    if state.cutter_comp in ("G41", "G42"):
        state.errors.append(
            f"Cutter compensation ({state.cutter_comp}) is on at line {line}: start "
            "before it is turned on, or after the G40."
        )
    if conditional:
        state.warnings.append(
            "The program has loops or ifs before this line: what they set up "
            "isn't shown. Check the state below."
        )
    if called:
        state.warnings.append(
            "The program calls subroutines before this line: they don't run when "
            "starting from a line, and what they set up isn't shown. Check the "
            "state below."
        )
    if state.computed:
        letters = ", ".join(sorted(state.computed))
        state.warnings.append(
            f"{letters} come from an expression before this line; the value shown "
            "may be wrong."
        )
    return state


def _track_block(blocks, label, keyword, in_sub, conditional, called):
    if keyword == "CALL":
        return in_sub, conditional, called or not in_sub
    if keyword in ("RETURN", "BREAK", "CONTINUE", "ELSE", "ELSEIF"):
        return in_sub, conditional, called
    if keyword == "WHILE" and blocks and blocks[-1] == (label, "DO"):
        blocks.pop()  # the end of do ... while
        return in_sub, conditional, called
    if keyword in _BLOCK_OPEN:
        blocks.append((label, keyword))
        if keyword == "SUB":
            in_sub += 1
        elif not in_sub:
            conditional = True
        return in_sub, conditional, called
    # An end keyword: close the matching block.
    for i in range(len(blocks) - 1, -1, -1):
        open_label, open_keyword = blocks[i]
        if open_label == label and _BLOCK_OPEN.get(open_keyword) == keyword:
            del blocks[i:]
            if keyword == "ENDSUB":
                in_sub = max(0, in_sub - 1)
            break
    return in_sub, conditional, called


def _apply_line(state, code, number):
    words = _WORD.findall(_NAME.sub("<>", code))
    g_codes, m_codes, values = [], [], {}
    for letter, raw in words:
        value = _value(raw)
        if letter == "G" and value is not None:
            g_codes.append(_g_code(value))
        elif letter == "M" and value is not None:
            m_codes.append(int(value))
        elif value is None:
            if letter in "FST":
                state.computed.add(letter)
            values[letter] = None
        else:
            values[letter] = value

    for g in g_codes:
        if g in ("20", "21"):
            state.units = "inch" if g == "20" else "mm"
        elif g in ("90", "91"):
            state.distance = "G" + g
        elif g in ("17", "18", "19"):
            state.plane = "G" + g
        elif g in ("93", "94", "95"):
            state.feed_mode = "G" + g
        elif "G" + g in WORKSPACES:
            state.workspace = "G" + g
        elif g in ("40", "41", "41.1", "42", "42.1"):
            state.cutter_comp = "G" + g.split(".")[0]
        elif g in ("43", "43.2"):
            state.tool_length = "G43"
            h = values.get("H")
            state.tool_length_h = int(h) if h is not None else state.tool
        elif g == "43.1":
            state.tool_length = "G43.1"
            state.tool_length_h = None
        elif g == "49":
            state.tool_length, state.tool_length_h = "G49", None
        elif g.startswith("92") and g not in ("92.1", "92.2"):
            state.errors.append(
                f"Line {number} sets G92 offsets: the start position can't be "
                "checked. Run the program from the start."
            )
        elif g == "10" and values.get("L") in (2.0, 20.0):
            state.errors.append(
                f"Line {number} changes a work offset (G10 L{values['L']:g}): the "
                "start position can't be checked. Run the program from the start."
            )

    if "F" in values:
        state.feed = values["F"]
    if "S" in values:
        state.speed = values["S"]
    if "T" in values:
        t = values["T"]
        state.selected_tool = int(t) if t is not None else None

    for m in m_codes:
        if m == 3:
            state.spindle = 1
        elif m == 4:
            state.spindle = -1
        elif m == 5:
            state.spindle = 0
        elif m == 7:
            state.mist = True
        elif m == 8:
            state.flood = True
        elif m == 9:
            state.mist = state.flood = False
        elif m == 6:
            state.tool = state.selected_tool
            # lyemna_m6.ngc ends with G49: the program's G43 after the
            # change is what turns the tool length back on.
            state.tool_length, state.tool_length_h = "G49", None
        elif m == 61:
            q = values.get("Q")
            state.tool = int(q) if q is not None else None
        elif m in (2, 30):
            state.errors.append(
                f"The program ends at line {number}, before the start line."
            )


def tool_per_line(lines):
    """For each program line (index = line - 1), the tool in the spindle
    for that line's moves: the last T word made active by M6 (or M61 Q),
    and None before the program changes tools (whatever is in the spindle
    then). An M6 counts for the moves on its own line too: LinuxCNC
    changes the tool before it moves. Subroutine bodies are skipped, as in
    scan(); a T from an expression is None."""
    tools = []
    selected = tool = None
    in_sub = 0
    for raw in lines[:MAX_PROGRAM_LINES]:
        code = _code_of(raw)
        o_word = _o_word(code)
        if o_word is not None:
            keyword = o_word[1]
            if keyword == "SUB":
                in_sub += 1
            elif keyword == "ENDSUB":
                in_sub = max(0, in_sub - 1)
            tools.append(tool)
            continue
        if not in_sub and code.strip() and not code.lstrip().startswith("#"):
            words = _WORD.findall(_NAME.sub("<>", code))
            values = {letter: _value(raw_value) for letter, raw_value in words if letter in "TQ"}
            m_codes = [int(v) for letter, raw_value in words if letter == "M"
                       for v in [_value(raw_value)] if v is not None]
            if "T" in values:
                t = values["T"]
                selected = int(t) if t is not None else None
            if 6 in m_codes:
                tool = selected
            elif 61 in m_codes and "Q" in values:
                q = values["Q"]
                tool = int(q) if q is not None else None
        tools.append(tool)
    return tools


# -- the program LinuxCNC runs from the line --------------------------------
#
# LinuxCNC's run from line reads the lines before the start line and throws
# away what they do - but only at the program's own level
# (emctaskmain.cc: emcTaskPlanLevel() == 0). A subroutine's lines, and so a
# remapped code's (our M6 is lyemna_m6.ngc), really run during that skip.
# A skipped "T1 M6" then changed tools through the rack, and even a change
# to the tool already in ended in LinuxCNC's own M6, which stops the
# spindle - the spindle the resume sequence had just started stayed off
# until the program's next M3. So LinuxCNC runs a copy of the program in
# which the lines before the start line have no remapped codes and no
# subroutine calls left: the resume sequence has already done their job
# (tool, length, spindle, coolant). Same line count, so the line numbers
# LinuxCNC reports still match the preview.

# Codes a REMAP line can name: G/M with a number, or T/S/F alone.
_REMAP_CODE = re.compile(r"^\s*(?:([GM])\s*(\d+(?:\.\d)?)|([TSF]))(?![\w.])", re.IGNORECASE)
# What a line's code is split around: comments and #<names> stay untouched.
_PROTECTED = re.compile(r"\([^)]*\)?|;.*|<[^>]*>")
# A word in code (a letter that isn't part of MOD, SQRT, ATAN...): letter,
# then a number, a parameter or a one-level [expression].
_CODE_WORD = re.compile(
    r"(?<![A-Z_])([A-Z])(?![A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+)|#\s*\d+|\[[^\[\]]*\])",
    re.IGNORECASE,
)
# A G or M code whose number is a parameter or an expression (M#1,
# M[...], M#<name>: the name itself is a protected piece).
_COMPUTED_GM = re.compile(r"(?<![A-Z_])([GM])(?![A-Z])\s*[\[#]", re.IGNORECASE)


def remapped_codes(remap_values):
    """The codes named by the ini's [RS274NGC] REMAP lines ("M6
    modalgroup=6 ngc=lyemna_m6" -> "M6"), as "G88.1" / "M6" / "T" strings.
    A line that names no code it can read raises ResumeError: an unknown
    remap could run during the skip, so starting from a line is refused."""
    codes = set()
    for value in remap_values:
        match = _REMAP_CODE.match(value or "")
        if match is None:
            raise ResumeError(f"Unreadable REMAP line in the ini: {value!r}.")
        letter, number, single = match.groups()
        codes.add(single.upper() if single else letter.upper() + _g_code(float(number)))
    return frozenset(codes)


def _strip_remapped(code, remapped):
    """`code` (no comments, no names) without its remapped words; also
    whether a G/M word's number can't be known (an expression)."""
    unknown = any(
        any(c[0] == m.group(1).upper() and len(c) > 1 for c in remapped)
        for m in _COMPUTED_GM.finditer(code)
    )

    def replace(match):
        letter, raw = match.group(1).upper(), match.group(2)
        if letter in "TSF":
            return " " if letter in remapped else match.group(0)
        value = _value(raw) if letter in "GM" else None
        if value is None:
            return match.group(0)
        return " " if letter + _g_code(value) in remapped else match.group(0)

    return _CODE_WORD.sub(replace, code), unknown


def skip_safe_lines(lines, start_line, remapped):
    """(lines, changed, problems): `lines` with, before `start_line` and at
    the program's own level (not in o<..> sub definitions), the subroutine
    calls emptied and the `remapped` codes' words removed. Comments and
    parameter names are kept as they are; the line count never changes.
    `problems` stop the start (a G/M code from an expression there could be
    a remapped one)."""
    if isinstance(start_line, bool) or not isinstance(start_line, int) or not 1 <= start_line <= len(lines):
        raise ResumeError(f"Line {start_line} is not in the program (1 to {len(lines)}).")
    out = list(lines)
    changed = False
    problems = []
    in_sub = 0
    for index in range(start_line - 1):
        raw = lines[index]
        o_word = _o_word(_code_of(raw))
        if o_word is not None:
            keyword = o_word[1]
            if keyword == "SUB":
                in_sub += 1
            elif keyword == "ENDSUB":
                in_sub = max(0, in_sub - 1)
            elif keyword == "CALL" and not in_sub:
                out[index] = ""
                changed = True
            continue
        if in_sub:
            continue
        pieces, last, unknown = [], 0, False
        for match in _PROTECTED.finditer(raw):
            code, bad = _strip_remapped(raw[last:match.start()], remapped)
            pieces += [code, match.group(0)]
            unknown = unknown or bad
            last = match.end()
        code, bad = _strip_remapped(raw[last:], remapped)
        pieces.append(code)
        unknown = unknown or bad
        if unknown:
            problems.append(
                f"Line {index + 1} has a G or M code from an expression: it can't be "
                "checked for codes that would run while LinuxCNC skips to the line."
            )
        new = "".join(pieces)
        if new != raw:
            out[index] = new.rstrip()
            changed = True
    return out, changed, problems


def arc_start_line(line_numbers, move_types, line):
    """(start, note): the line to really start from, and a sentence when it
    moved. A line in the middle of a chain of arcs moves back to the line
    where the chain starts: starting inside it would leave a mark on a
    finished contour, where the tool comes down. `line_numbers` and
    `move_types` are the preview's (one entry per point)."""
    first = next(
        (j for j in range(1, len(line_numbers)) if line_numbers[j] >= line), None
    )
    if first is None:
        return line, None
    start = first
    while start - 1 >= 1 and move_types[start - 1] == "arc" and move_types[start] == "arc":
        start -= 1
    adjusted = line_numbers[start]
    if adjusted >= line:
        return line, None
    return adjusted, (
        f"Line {line} is in the middle of an arc. Adjusted to line {adjusted} "
        "instead (arc start)."
    )


def start_point(points, line_numbers, workspaces, line):
    """(x, y, z, workspace): where the tool is when the program reaches
    `line`, in mm and work coordinates of that workspace - the start of
    the first move at or after the line. None when there is no move."""
    first = next(
        (j for j in range(1, len(line_numbers)) if line_numbers[j] >= line), None
    )
    if first is None:
        return None
    x, y, z = points[first - 1]
    return float(x), float(y), float(z), workspaces[first]


@dataclass
class MachineState:
    """The machine now, from the bridge (LinuxCNCBridge.machine_snapshot)."""

    homed: bool = False
    machine_on: bool = False
    tool: int = -1
    spindle: int = 0           # 1 forward, -1 reverse, 0 off
    speed: float = 0.0
    mist: bool = False
    flood: bool = False
    units: str = "mm"
    incremental: bool = False
    workspace: str = "G54"
    tool_length_on: bool = False
    position: tuple = (0.0, 0.0, 0.0)  # work coordinates, machine units
    home_z: float | None = None        # machine Z of the home position


def check(state, machine, start):
    """Problems that stop the start (list of sentences), added to the
    program's own errors."""
    problems = list(state.errors)
    if not machine.machine_on:
        problems.append("Turn the machine on first (Reset).")
    if not machine.homed:
        problems.append("Home all axes first.")
    if machine.home_z is None:
        problems.append("The ini has no usable home Z to lift the tool to.")
    if start is None:
        problems.append(f"No moves at or after line {state.line}.")
    elif start[3] not in WORKSPACES:
        problems.append(f"Unknown workspace {start[3]!r} at the start point.")
    if state.spindle in (1, -1) and (state.speed is None or "S" in state.computed):
        problems.append("The spindle speed at this line isn't known: set S on the line.")
    if state.tool is not None and state.tool < 0:
        problems.append("The tool at this line isn't known.")
    if "T" in state.computed and state.tool is not None:
        problems.append("The tool at this line comes from an expression.")
    return problems


def needs_tool_change(state, machine):
    """The tool to load first, or None when the right one is in."""
    if state.tool is None or state.tool == machine.tool:
        return None
    return state.tool


def _num(value, digits=4):
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def sequence(state, machine, start, spindle_delay=SPINDLE_DELAY_DEFAULT,
             approach_feed=APPROACH_FEED_DEFAULT):
    """The MDI lines sent before the program runs from state.line.

    Order: lift to the home Z (G53, so neither the offset nor the tool
    length changes where it goes), tool change, tool length, spindle and
    its delay, coolant, rapid over the start point, feed down to it, then
    the machine's units and distance mode back as they were (the program
    sets its own while LinuxCNC reads up to the start line)."""
    if start is None or machine.home_z is None:
        raise ResumeError("No start point.")
    if not (isinstance(spindle_delay, (int, float)) and 0 <= spindle_delay <= SPINDLE_DELAY_MAX):
        raise ResumeError(f"Spindle delay must be 0 to {SPINDLE_DELAY_MAX:g} s.")
    if not (isinstance(approach_feed, (int, float))
            and APPROACH_FEED_MIN <= approach_feed <= APPROACH_FEED_MAX):
        raise ResumeError(
            f"Approach feed must be {APPROACH_FEED_MIN:g} to {APPROACH_FEED_MAX:g} mm/min."
        )
    x, y, z, workspace = start
    if not all(math.isfinite(v) for v in (x, y, z, machine.home_z)):
        raise ResumeError("The start point is not a number.")
    if workspace not in WORKSPACES:
        raise ResumeError(f"Unknown workspace {workspace!r}.")

    lines = ["(Resume sequence for starting from line %d)" % state.line,
             f"G90 G53 G0 Z{_num(machine.home_z)}"]
    tool = needs_tool_change(state, machine)
    if tool is not None:
        lines.append(f"M6 T{tool}")
    if state.tool_length == "G43":
        h = state.tool_length_h
        lines.append(f"G43 H{h}" if h is not None and h >= 0 else "G43")
    elif state.tool_length == "G49":
        lines.append("G49")
    if state.spindle in (1, -1):
        lines.append(f"S{_num(state.speed, 1)} M{3 if state.spindle == 1 else 4}")
        if spindle_delay > 0:
            lines.append(f"G4 P{_num(spindle_delay, 2)}")
    elif state.spindle == 0:
        lines.append("M5")
    if state.mist or state.flood:
        if state.mist:
            lines.append("M7")
        if state.flood:
            lines.append("M8")
    elif state.mist is False or state.flood is False:
        lines.append("M9")
    lines.append(f"G21 G90 {workspace} G0 X{_num(x)} Y{_num(y)}")
    lines.append(f"G21 G90 G94 {workspace} G1 Z{_num(z)} F{_num(approach_feed, 1)}")
    lines.append(("G20" if machine.units == "inch" else "G21")
                 + (" G91" if machine.incremental else " G90"))
    return lines


def mdi_lines(lines):
    """The lines that are really sent (the comment header is only shown)."""
    return [line for line in lines if not line.startswith("(")]


def default_approach_feed(state):
    """The program's feed at the line, capped to APPROACH_FEED_DEFAULT."""
    feed = state.feed_mm
    if feed is None or feed <= 0 or "F" in state.computed or state.feed_mode == "G93":
        return APPROACH_FEED_DEFAULT
    return max(APPROACH_FEED_MIN, min(feed, APPROACH_FEED_DEFAULT))

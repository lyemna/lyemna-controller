# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Toolpath extraction backed by LinuxCNC's rs274ngc interpreter.

Uses the vendored ``rs274`` package (see third_party/rs274/README.md) together
with the compiled ``gcode`` extension module that ships with a LinuxCNC
installation. Where that module isn't installed (e.g. Windows dev machines),
falls back to a minimal G0/G1 parser - see ``_parse_gcode_points_legacy``.
"""

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

_THIRD_PARTY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "third_party")
if _THIRD_PARTY not in sys.path:
    sys.path.insert(0, _THIRD_PARTY)

try:
    # rs274.interpret itself does `import gcode`, so this is where the
    # compiled LinuxCNC extension module is actually required.
    from rs274.interpret import Translated, ArcsToSegmentsMixin
    import gcode
except ImportError as exc:  # pragma: no cover - only importable on a LinuxCNC host
    class Translated:
        pass

    class ArcsToSegmentsMixin:
        pass

    gcode = None
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None

log = logging.getLogger(__name__)

# g5x_index is 1-9 for G54-G59.3 (1=G54 .. 6=G59, 7=G59.1, 8=G59.2,
# 9=G59.3) - the standard NML/rs274ngc numbering, not zero-based.
WORKSPACES = ("G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3")


def _workspace_name(g5x_index):
    i = max(1, min(g5x_index, len(WORKSPACES))) - 1
    return WORKSPACES[i]


class GcodeParseError(RuntimeError):
    """Raised when the rs274ngc interpreter fails to parse a file."""


class PointCollectorCanon(Translated, ArcsToSegmentsMixin):
    """Canonical-function receiver that records the toolpath as XYZ points.

    Implements the subset of the interpreter's canonical callback interface
    needed for a flat backplot: traverses, feeds, and arcs. Arcs arrive via
    ArcsToSegmentsMixin.arc_feed, which tessellates them and calls
    straight_arcsegments. A handful of other canonical calls are also
    required stubs: INIT_CANON queries get_external_length_units,
    get_external_angular_units, get_axis_mask, and get_tool before the
    first line is even read, and a missing method there surfaces as an
    opaque "parse_file interp_error" RuntimeError rather than a clean
    AttributeError. next_line/comment are called per-line and are true
    no-ops for a flat backplot; set_feed_rate records the active F word
    for the job time estimate.

    Real-world files also call canonical functions this class has no use
    for (spindle on/off, coolant, dwell, tool change, feed/speed override,
    ...) - __getattr__ answers any of those with a no-op so an unhandled
    one doesn't surface as the same opaque RuntimeError.
    """

    def __init__(self):
        self.points = []
        # Source G-code line number (1-indexed) each entry in self.points
        # came from, taken from next_line()'s state.sequence_number - lets
        # the UI highlight the line currently being executed during
        # playback, since one line can produce zero, one, or many points
        # (arcs/canned cycles), so points and lines don't map 1:1.
        self.line_numbers = []
        # "rapid" (G0/straight_traverse), "feed" (G1/straight_feed), or
        # "arc" (G2/G3/straight_arcsegments) for each entry in self.points -
        # lets the UI color rapid/linear/arc moves differently, matching
        # every other CAM/backplot viewer.
        self.move_types = []
        # Active work offset (G54.."G59.3") at the time each point in
        # self.points was recorded - g5x_index is set by
        # Translated.set_g5x_offset() (see rs274/interpret.py) whenever a
        # G54..G59.3 word is interpreted, defaulting to 1 (G54) before the
        # first such word appears, same as a real machine's power-on default.
        self.workspaces = []
        self.g5x_index = 1
        # Active feed rate (F word, internal units/min - inches, like the
        # points) when each point in self.points was recorded; rapids
        # carry it too but move at the machine's max velocity instead.
        # Feeds the job time estimate.
        self.feed_rates = []
        self.feed_rate = 0.0
        self.arcdivision = 64
        self.parameter_file = None
        # Last output position (x,y,z,a,b,c,u,v,w) - gcode.arc_to_segments()
        # (called from ArcsToSegmentsMixin.arc_feed) reads this directly to
        # know the position an arc starts from; not just informational.
        self.lo = (0.0,) * 9
        self.state = None

    def _current_line(self):
        return getattr(self.state, "sequence_number", 0)

    def straight_traverse_translated(self, x, y, z, *_axes):
        self.points.append((x, y, z))
        self.line_numbers.append(self._current_line())
        self.move_types.append("rapid")
        self.workspaces.append(_workspace_name(self.g5x_index))
        self.feed_rates.append(self.feed_rate)
        self.lo = (x, y, z, *_axes)

    def straight_feed_translated(self, x, y, z, *_axes):
        self.points.append((x, y, z))
        self.line_numbers.append(self._current_line())
        self.move_types.append("feed")
        self.workspaces.append(_workspace_name(self.g5x_index))
        self.feed_rates.append(self.feed_rate)
        self.lo = (x, y, z, *_axes)

    def straight_arcsegments(self, segs):
        line = self._current_line()
        workspace = _workspace_name(self.g5x_index)
        for x, y, z, *_axes in segs:
            self.points.append((x, y, z))
            self.line_numbers.append(line)
            self.move_types.append("arc")
            self.workspaces.append(workspace)
            self.feed_rates.append(self.feed_rate)
        if segs:
            self.lo = tuple(segs[-1])

    def set_plane(self, plane):
        self.plane = plane

    def get_external_length_units(self):
        return 1.0

    def get_external_angular_units(self):
        return 1.0

    def get_axis_mask(self):
        return 0b111111

    def get_tool(self, pocket):
        return (-1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)

    def get_block_delete(self):
        return False

    def next_line(self, state):
        self.state = state

    def comment(self, text):
        pass

    def set_feed_rate(self, rate):
        self.feed_rate = rate

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kwargs: None


def _parse_gcode_points_legacy(file_path, workspace="G54"):
    """Minimal G0/G1 absolute-move parser, used when the real rs274ngc
    interpreter (the ``gcode`` extension module) is not available.

    Does not tessellate arcs (no canned cycles or incremental mode either)
    - a G2/G3 move is still drawn as a straight line to its endpoint, only
    tagged with the "arc" move type - only good enough for previewing
    simple toolpaths during development off the target LinuxCNC platform.
    The real interpreter (used whenever the `gcode` extension module is
    available) handles all of this.

    Like the real parser, points are in program coordinates (no work
    offset applied) - see parse_gcode_points.

    Returns (points, line_numbers, move_types, workspaces, feed_rates):
    line_numbers[i] is the 1-indexed source line that produced points[i],
    move_types[i] is "rapid" (G0), "feed" (G1), or "arc" (G2/G3),
    workspaces[i] is the active work offset name (e.g. "G54") when the
    point was produced, and feed_rates[i] the active F word (file units/
    min, assumed mm) - mirroring the real parser's output shape so callers
    don't need to special-case the fallback.
    """
    points = []
    line_numbers = []
    move_types = []
    workspaces = []
    feed_rates = []
    feed_rate = 0.0
    x, y, z = 0.0, 0.0, 10.0
    in_motion_mode = False
    current_move_type = "feed"
    current_workspace = workspace if workspace in WORKSPACES else WORKSPACES[0]

    text = Path(file_path).read_text(encoding="ascii", errors="ignore")
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split(";", 1)[0]
        while "(" in line and ")" in line:
            start = line.find("(")
            end = line.find(")", start)
            if end == -1:
                break
            line = line[:start] + line[end + 1:]

        tokens = [tok.strip().upper() for tok in line.strip().split() if tok.strip()]
        if not tokens:
            continue

        new_x, new_y, new_z = x, y, z
        for tok in tokens:
            if tok in ("G0", "G00"):
                in_motion_mode = True
                current_move_type = "rapid"
            elif tok in ("G1", "G01"):
                in_motion_mode = True
                current_move_type = "feed"
            elif tok in ("G2", "G02", "G3", "G03"):
                in_motion_mode = True
                current_move_type = "arc"
            elif tok in WORKSPACES:
                current_workspace = tok
            elif tok[:1] == "F":
                try:
                    feed_rate = float(tok[1:])
                except ValueError:
                    continue
            elif tok[:1] in ("X", "Y", "Z"):
                try:
                    value = float(tok[1:])
                except ValueError:
                    continue
                if tok[0] == "X":
                    new_x = value
                elif tok[0] == "Y":
                    new_y = value
                else:
                    new_z = value

        if in_motion_mode and (new_x, new_y, new_z) != (x, y, z):
            points.append((new_x, new_y, new_z))
            line_numbers.append(line_no)
            move_types.append(current_move_type)
            workspaces.append(current_workspace)
            feed_rates.append(feed_rate)

        x, y, z = new_x, new_y, new_z

    return points, line_numbers, move_types, workspaces, feed_rates


_MM_PER_INCH = 25.4

# -- tool words, blanked before the preview parse ----------------------------
#
# The standalone interpreter segfaults on anything that looks a tool up in
# LinuxCNC's tool table (a null tool-data pointer: only a linuxcnc.stat()
# session attaches it): T words, G43/G43.2 H, G41/G42 D, M61 Q and the
# G10 L1/L10/L11 table writes. Attaching the table here isn't an option -
# it's a shared-memory file the running machine owns. The preview doesn't
# need it either: PointCollectorCanon.get_tool reports every tool as zero
# length and diameter, and points are program coordinates, so the file
# without those words gives the same path. Words are blanked in place and
# no line is removed, so line numbers still match the source file.

# Comments are kept as they are, and so are names (#<tool>, o<sub>): each
# stands in as a letter-free placeholder while the words are removed, so a
# letter inside one is never taken for a word but T#<tool> still is one.
_COMMENT = re.compile(r"\([^)]*\)?|;.*")
_NAME = re.compile(r"<[^>]*>")
_PLACEHOLDER_BASE = 0xE000  # Unicode private use: never in a G-code file
_PLACEHOLDER_COUNT = 0xF900 - _PLACEHOLDER_BASE
_PLACEHOLDER = re.compile("<([-])>")
# A word's value: a number, a parameter or a one-level [expression].
_VALUE = r"\s*(?:[-+]?(?:\d+\.?\d*|\.\d+)|#\d+|#<[^>]*>|\[[^\[\]]*\])"
# (?<![A-Z]): a letter inside a function name (SQRT[..]) isn't a word.
_T_WORD = re.compile(r"(?<![A-Z])T" + _VALUE, re.I)
_H_WORD = re.compile(r"(?<![A-Z])H" + _VALUE, re.I)
_D_WORD = re.compile(r"(?<![A-Z])D" + _VALUE, re.I)
_Q_WORD = re.compile(r"(?<![A-Z])Q" + _VALUE, re.I)
# G43.1 and G41.1/G42.1 carry their own values, no table lookup.
_G43_H = re.compile(r"(?<![A-Z])G\s*0*43(?:\.0*2)?(?![.\d])", re.I)
_G41_G42 = re.compile(r"(?<![A-Z])G\s*0*4[12](?![.\d])", re.I)
_M61 = re.compile(r"(?<![A-Z])M\s*0*61(?![.\d])", re.I)
_G10 = re.compile(r"(?<![A-Z])G\s*0*10(?![.\d])", re.I)
_L_TOOL_TABLE = re.compile(r"(?<![A-Z])L\s*0*(?:1|10|11)(?![.\d])", re.I)


def _strip_tool_words_from_code(code):
    if _G10.search(code) and _L_TOOL_TABLE.search(code):
        return None  # a tool table write: the whole line's code goes
    code = _T_WORD.sub("", code)
    if _G43_H.search(code):
        code = _H_WORD.sub("", code)
    if _G41_G42.search(code):
        code = _D_WORD.sub("", code)
    if _M61.search(code):
        code = _Q_WORD.sub("", _M61.sub("", code))
    return code


def strip_tool_words(line):
    """`line` without the words that make the standalone interpreter look
    a tool up (see above). Comments and names are left alone."""
    # G43 and its H can be anywhere on the line, around a comment too, so
    # the code pieces are cleaned together: joined with a character G-code
    # can't contain, then split back between the comments.
    pieces = _COMMENT.split(line)
    comments = _COMMENT.findall(line)
    names = []

    def hide(match):
        names.append(match.group(0))
        return f"<{chr(_PLACEHOLDER_BASE + len(names) - 1)}>"

    code = "\0".join(pieces)
    if len(_NAME.findall(code)) > _PLACEHOLDER_COUNT:
        return line  # not a real program line; let the interpreter reject it
    code = _NAME.sub(hide, code)
    cleaned = _strip_tool_words_from_code(code)
    if cleaned is None:
        pieces = [""] * len(pieces)
    else:
        cleaned = _PLACEHOLDER.sub(lambda m: names[ord(m.group(1)) - _PLACEHOLDER_BASE], cleaned)
        pieces = cleaned.split("\0")
    out = [pieces[0]]
    for comment, piece in zip(comments, pieces[1:]):
        out += [comment, piece]
    return "".join(out)


def _preview_copy(file_path):
    """Path of a temporary copy of `file_path` with strip_tool_words
    applied to every line; the caller deletes it."""
    # latin-1 maps every byte to one character, so any file round-trips.
    text = Path(file_path).read_bytes().decode("latin-1")
    cleaned = []
    for line in text.splitlines(keepends=True):
        code = line.rstrip("\r\n")
        cleaned.append(strip_tool_words(code) + line[len(code):])
    with tempfile.NamedTemporaryFile(
        "wb", prefix="rs274_preview_", suffix=".ngc", delete=False
    ) as tmp:
        tmp.write("".join(cleaned).encode("latin-1"))
        return tmp.name


_WORKER_FLAG = "--rs274-worker"
_WORKER_PARSE_ERROR_CODE = 2
_WORKER_TIMEOUT_S = 60


def _parse_gcode_points_rs274(file_path, units_mm, workspace="G54"):
    """Parse with the real rs274ngc interpreter. Only safe to call from the
    isolated worker subprocess - see the module docstring in parse_gcode_points.

    Returns (points, line_numbers, move_types, workspaces, feed_rates) -
    see PointCollectorCanon."""
    canon = PointCollectorCanon()

    # A parameter file holding only 5220 (the active coordinate system,
    # 1=G54 .. 9=G59.3): the interpreter starts in that workspace, same as
    # the real machine would, while every offset stays zero - so points
    # come back in program coordinates and the viewer places them on the
    # live offsets itself (see Viewport3DWidget._apply_work_offsets).
    # Copying the machine's real .var file instead would bake in whatever
    # offsets were last saved to disk, which lag behind a touch-off.
    g5x_index = WORKSPACES.index(workspace) + 1 if workspace in WORKSPACES else 1
    with tempfile.NamedTemporaryFile(
        "w", prefix="rs274_var_", suffix=".var", delete=False
    ) as tmp:
        tmp.write(f"5220\t{g5x_index:.6f}\n")
        canon.parameter_file = tmp.name

    preview_path = None
    try:
        preview_path = _preview_copy(file_path)
        unitcode = "G21" if units_mm else "G20"
        result, seq = gcode.parse(preview_path, canon, unitcode, "G90")

        if result > gcode.MIN_ERROR:
            raise GcodeParseError(gcode.strerror(result))
    finally:
        for path in (canon.parameter_file, preview_path):
            if path is None:
                continue
            try:
                os.remove(path)
            except OSError:
                pass

    if units_mm:
        points = [(x * _MM_PER_INCH, y * _MM_PER_INCH, z * _MM_PER_INCH) for x, y, z in canon.points]
        feed_rates = [rate * _MM_PER_INCH for rate in canon.feed_rates]
    else:
        points = canon.points
        feed_rates = canon.feed_rates
    return points, canon.line_numbers, canon.move_types, canon.workspaces, feed_rates


def motion_groups(line_numbers, move_types):
    """How the parsed points group into LinuxCNC motions, as
    (ends, point_motion): ends[k] is the index of the last point of motion
    k, point_motion[i] the motion point i belongs to.

    LinuxCNC queues one motion (one motion_id) per straight move and one
    per whole arc, but the preview splits an arc into many points, so a
    point count runs ahead of motion_id on every G2 / G3. Consecutive arc
    points from the same line are one arc. Two arcs in a row from the same
    line (a loop) count as one here: that puts a motion's end later on the
    path, never earlier, so progress following it can lag only less."""
    ends = []
    point_motion = []
    for i, kind in enumerate(move_types):
        same_arc = (
            i > 0
            and kind == "arc"
            and move_types[i - 1] == "arc"
            and line_numbers[i] == line_numbers[i - 1]
        )
        if same_arc:
            ends[-1] = i
        else:
            ends.append(i)
        point_motion.append(len(ends) - 1)
    return ends, point_motion


def parse_gcode_points(file_path, units_mm=True, workspace="G54"):
    """Parse a G-code file and return (points, line_numbers, move_types,
    workspaces, feed_rates): an ordered list of (x, y, z) points, a parallel list
    where line_numbers[i] is the 1-indexed source line that produced
    points[i] - one line can produce zero, one, or many points (arcs/
    canned cycles), so this is what lets a UI track "the line currently
    being executed" during playback rather than assuming a 1:1
    point-to-line mapping - a parallel list where move_types[i] is
    "rapid" (G0), "feed" (G1), or "arc" (G2/G3), for coloring rapid/
    linear/arc moves differently, a parallel list where workspaces[i] is the active
    work offset name (e.g. "G54") when points[i] was produced, and a
    parallel list where feed_rates[i] is the active feed rate (units/min,
    same units as the points) for the job time estimate.

    Points are in program coordinates: no G54..G59.3/G92 offset is
    applied, so the caller adds each point's workspace offset itself and
    can re-place the path after a touch-off without re-parsing.
    `workspace` is the coordinate system active before the program's
    first G54..G59.3 word (the machine's current one), which decides
    workspaces[i] for those leading points.

    Uses the real rs274ngc interpreter via the vendored rs274 package when
    available (i.e. on a machine with LinuxCNC installed). Otherwise falls
    back to a minimal local G0/G1 parser - see _parse_gcode_points_legacy.

    Points (and feed rates) are returned in millimeters when units_mm is
    True (the default), matching the legacy fallback parser. The real
    interpreter's canon callbacks always report coordinates and feed rates
    in inches internally regardless of the file's G20/G21 mode, so that
    result is converted back to mm here.

    The actual parse runs in a short-lived subprocess, not in-process. This
    build's rs274ngc/tooldata libraries segfault (null-pointer dereference
    in libtooldata's tool index lookup) on tool words (T.., G43 H..) when
    driven standalone like this - outside a full LinuxCNC session, nothing
    ever initializes the tool table those libraries expect. The worker
    parses a copy with those words blanked out (strip_tool_words), and
    stays a separate process for anything else native that could crash:
    no Python try/except can catch that, so it never takes the GUI down.
    """
    if gcode is None:
        log.warning(
            "'gcode' extension module not available (%s); using the legacy "
            "fallback G-code parser, which does not support arcs or canned "
            "cycles.",
            _IMPORT_ERROR,
        )
        return _parse_gcode_points_legacy(file_path, workspace)

    try:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), _WORKER_FLAG,
             str(file_path), "1" if units_mm else "0", workspace],
            capture_output=True,
            timeout=_WORKER_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        raise GcodeParseError(f"timed out parsing {file_path}")

    if proc.returncode == 0:
        payload = json.loads(proc.stdout)
        points = [tuple(point) for point in payload["points"]]
        return (points, payload["line_numbers"], payload["move_types"],
                payload["workspaces"], payload["feed_rates"])
    if proc.returncode == _WORKER_PARSE_ERROR_CODE:
        raise GcodeParseError(proc.stderr.decode("utf-8", "replace").strip())
    raise GcodeParseError(
        f"the G-code interpreter crashed while parsing this file (exit code {proc.returncode})"
    )


def _run_as_worker(file_path, units_mm, workspace):
    try:
        points, line_numbers, move_types, workspaces, feed_rates = _parse_gcode_points_rs274(
            file_path, units_mm, workspace
        )
    except GcodeParseError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(_WORKER_PARSE_ERROR_CODE)
    json.dump(
        {
            "points": points,
            "line_numbers": line_numbers,
            "move_types": move_types,
            "workspaces": workspaces,
            "feed_rates": feed_rates,
        },
        sys.stdout,
    )


if __name__ == "__main__" and len(sys.argv) >= 5 and sys.argv[1] == _WORKER_FLAG:
    _run_as_worker(sys.argv[2], sys.argv[3] == "1", sys.argv[4])

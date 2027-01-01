# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Known problems: from log lines to what happened, why, and how to fix
it, with the exact line (and file:line) it came from. No Qt, so the rules
are tested on their own and the launcher can use them before any window.

A Rule is a regular expression searched in each log line, plus the
operator's text; `{name}` in the texts takes the match's named groups.
The first rule that matches a line wins, so the specific ones come before
the general ones. A Python traceback is read as one block: its last frame
in the controller (or a plugin) is the "where", its exception line is
matched against the rules (ModuleNotFoundError...), and an exception no
rule knows still gets "Unexpected error" with that place.

Adding a known problem (docs/dev/logs-and-reports.md):
- in the controller: a Rule in RULES (with a test in tests/test_diagnosis.py
  and a section in docs/user/troubleshooting.md, named in `help`);
- from a plugin: context.add_problem_rule(...) for a line its log writes,
  or context.report_problem(text, why=..., fix=...) for a problem it finds
  itself (report()). A plugin's problems name the plugin, so the bug
  report goes to its author (support.contact_for).
"""

import dataclasses
import re
from pathlib import Path
from dataclasses import dataclass, field

TROUBLESHOOTING = "troubleshooting.md"
MAX_TEXT = 600
MAX_FIX_STEPS = 8
MAX_PLUGIN_RULES = 20
MAX_REPORTED = 50

_TRACEBACK = "Traceback (most recent call last):"
_FRAME = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+)(?:, in (?P<func>.+))?')
_PLUGIN_LOGGER = re.compile(r"\blyemna\.plugins\.(?P<id>[a-z][a-z0-9_]{2,31})\b")
_PLUGIN_PATH = re.compile(r"[/\\]plugins[/\\](?:\.)?(?P<id>[a-z][a-z0-9_]{2,31})[/\\]")
_LEVEL = re.compile(r"\b(?P<level>CRITICAL|ERROR|WARNING)\b")


@dataclass(frozen=True)
class Rule:
    key: str
    pattern: str
    title: str
    what: str
    why: str
    fix: tuple
    help: str = ""              # a heading of docs/user/troubleshooting.md
    severity: str = "error"     # "error" or "warning"
    plugin: str = ""            # set for a plugin's own rule: its author is the contact

    def compiled(self):
        return re.compile(self.pattern)


@dataclass
class Finding:
    """One problem found: the operator's explanation, where it came from
    (`where`, e.g. "lyemna_machine.hal, line 12"), the log lines to mark
    (`lines`, indices into the lines diagnosed), and the plugin it comes
    from ("" for the controller itself)."""
    key: str
    title: str
    what: str
    why: str
    fix: list
    where: str = ""
    lines: list = field(default_factory=list)
    help: str = ""
    severity: str = "error"
    plugin: str = ""
    detail: str = ""            # the raw message, for the report


def _r(key, pattern, title, what, why, fix, help_heading="", severity="error"):
    return Rule(key, pattern, title, what, why, tuple(fix), help_heading, severity)


# The controller's known problems, most specific first.
RULES = [
    # -- LinuxCNC start ---------------------------------------------------------
    _r("ethercat_permission", r"(?:/dev/EtherCAT\d+.*Permission denied|Permission denied.*/dev/EtherCAT\d+)",
       "No access to the EtherCAT master",
       "LinuxCNC could not open the EtherCAT master device (/dev/EtherCAT0).",
       "The device exists but your user is not allowed to use it: it must belong to the "
       "group of the user that runs the controller (cnc).",
       ["Check it: ls -l /dev/EtherCAT0 (the group should be cnc, mode crw-rw----).",
        "Fix the udev rule that sets the group (MODE=\"0660\", GROUP=\"cnc\"), then unplug or "
        "restart the master: sudo systemctl restart ethercat.",
        "Never make it world-writable (chmod 666): any program could then move the machine."],
       "The machine won't start: EtherCAT"),
    _r("ethercat_master",
       r"(?i)(?:lcec|ethercat)\b.*(?:request(?:ing)? master \d+ failed|failed to (?:open|request|get)|"
       r"no such device|cannot open|master .*not (?:found|available))",
       "The EtherCAT master is not running",
       "LinuxCNC could not reach the EtherCAT master: the drives and I/O modules can't be used.",
       "The EtherCAT service is stopped, its network port is wrong or unplugged, or the "
       "kernel module did not load after an update.",
       ["Run: sudo systemctl status ethercat (it should be active).",
        "Run: ethercat slaves - it must list all 9 devices, in ethercat-conf.xml's order.",
        "Check the network cable to the first drive and the power of the drives.",
        "After a kernel update, reinstall the EtherCAT master for that kernel."],
       "The machine won't start: EtherCAT"),
    _r("ethercat_slave",
       r"(?i)lcec\b.*(?:slave|position)\s*\d+.*(?:not found|mismatch|wrong|invalid|missing)",
       "An EtherCAT device is missing or different",
       "A drive or I/O module on the EtherCAT line is not the one ethercat-conf.xml expects.",
       "A device is off or unplugged, the cable order changed, or a device was replaced by "
       "another model.",
       ["Run: ethercat slaves and compare it with ethercat-conf.xml, line by line.",
        "Check the power and the cables of the device named in the log.",
        "If a device was replaced, put the new one's vendor and product id in ethercat-conf.xml."],
       "The machine won't start: EtherCAT"),
    _r("hal_file",
       r"(?P<file>[\w./~-]+\.(?:hal|tcl)):(?P<line>\d+):\s*(?P<msg>.+)",
       "A HAL file has an error",
       "LinuxCNC stopped while loading {file}, at line {line}: {msg}",
       "That line names a pin, a signal or a component that isn't there, or connects two "
       "things that can't be connected (a wrong name, a type mismatch, a pin with two writers).",
       ["Open {file} and look at line {line} (it is marked in the log below).",
        "Check the names: halcmd show pin (in a running LinuxCNC) lists every pin.",
        "If you changed this file recently, its .bak copy has the version from before.",
        "With the HAL editor on, the HAL section shows the file's problems on the graph."],
       "The machine won't start: a HAL file"),
    _r("hal_error", r"HAL: ERROR: (?P<msg>.+)",
       "HAL reported an error",
       "HAL refused a command: {msg}",
       "A component could not be loaded, or a pin or signal name is wrong in the machine's HAL files.",
       ["Look at the log lines just before this one: they name the file and the command.",
        "Check the component's name and options in the HAL file."],
       "The machine won't start: a HAL file"),
    _r("already_running", r"(?i)(?:LinuxCNC (?:is )?(?:still|already) running|another .*linuxcnc.* running)",
       "LinuxCNC is already running",
       "A second LinuxCNC could not start: one is still running.",
       "The controller was started twice, or the last one did not close completely.",
       ["Close the other controller window (or wait a few seconds after closing it).",
        "If none is open, restart the computer."],
       "Restarting the controller"),
    _r("realtime",
       r"(?i)(?:rtapi_app|RTAPI)\b.*(?:error|failed|cannot|could not)|Realtime system did not load",
       "The realtime system did not start",
       "LinuxCNC's realtime part (rtapi) could not start or load a module.",
       "The computer does not run the realtime kernel, a module is missing after an update, or "
       "an earlier LinuxCNC did not close completely.",
       ["Restart the computer and start the controller again.",
        "Check that the realtime kernel runs: uname -a should say PREEMPT_RT.",
        "Look at the line above this one in the log: it names the module."],
       "Restarting the controller"),
    _r("ini_missing",
       r"(?i)(?:ini file not found|can't open ini|could not (?:find|open) ini ?file|"
       r"INIFILE\b.*(?:not found|does not exist))(?:[: ]+(?P<file>\S+))?",
       "The machine's ini file was not found",
       "The controller was asked to start with an ini file that isn't there.",
       "The file was renamed or moved, or the start command has a typing error.",
       ["Start it with the right file: linuxcnc lyemna_machine.ini (real machine) or lyemna_sim.ini.",
        "Check the desktop shortcut's command if you start it from there."],
       "Restarting the controller"),
    # -- the UI --------------------------------------------------------------------
    _r("linuxcnc_connection",
       r"(?i)(?:emcStatusBuffer invalid|could not connect to linuxcnc|NML\b.*(?:error|timed out))",
       "No connection to LinuxCNC",
       "The screen lost its connection to LinuxCNC (or never got it).",
       "LinuxCNC stopped or crashed under the screen, or did not finish starting.",
       ["Close the controller and start it again.",
        "If it happens again, send a bug report: the log shows what LinuxCNC did last."],
       "Restarting the controller"),
    _r("display",
       r"(?i)(?:could not connect to display|qt\.qpa\.xcb: could not connect|cannot open display)",
       "No screen to show the controller on",
       "The controller could not open its window: there was no display.",
       "It was started from a remote terminal (ssh) or before the desktop was ready.",
       ["Start it from the desktop, or set DISPLAY=:0 in the terminal first.",
        "On a kiosk, check that the desktop starts before the controller."],
       "Restarting the controller"),
    _r("opengl",
       r"(?i)(?:vtkShaderProgram|vtkOpenGL\w*.*(?:error|failed)|GLX\b.*(?:error|failed|BadWindow)|"
       r"could not (?:create|initialize) (?:an? )?(?:OpenGL|GL) context|failed to create OpenGL)",
       "The 3D view could not draw",
       "The graphics driver refused what the 3D view asked for (OpenGL).",
       "The driver is too old or missing, or the remote desktop has no 3D support. On the "
       "Raspberry Pi the OpenGL 3.2 override must be on (main.py sets it).",
       ["Start the controller from the computer's own screen, not a remote desktop.",
        "Update the system: sudo apt update && sudo apt full-upgrade.",
        "On the Pi, start it with python3 main.py (it sets MESA_GL_VERSION_OVERRIDE=3.2)."],
       "The 3D view is slow"),
    _r("pendant_port",
       r"(?i)(?:pendant|esp32)\b.*(?:could not open|no such file|permission denied|not found).*"
       r"(?P<port>/dev/tty\w+)?",
       "The pendant (or ESP32 board) can't be reached",
       "The serial port of the pendant or the ESP32 board could not be opened.",
       "It is unplugged, it came up on another port (ttyACM1...), or your user is not in the "
       "dialout group.",
       ["Plug it in again and wait 5 seconds.",
        "Check: ls /dev/ttyACM* /dev/ttyUSB*.",
        "Add your user to the dialout group once: sudo adduser $USER dialout, then log in again."],
       "The pendant doesn't work", "warning"),
    _r("atc_manual", r"ATC switched to Manual: (?P<msg>.+)",
       "The tool changer was switched to Manual",
       "The automatic tool changer was set to Manual for safety: {msg}",
       "A rack setting is out of the machine's travel or the sensor setting is wrong; the "
       "controller never leaves the changer armed with a bad setting.",
       ["Open Settings › ATC, correct the value named above and Save.",
        "Then switch the ATC back to Auto."],
       "The machine won't switch on", "warning"),
    _r("plugin_failed", r"Plugin (?P<name>.+?) (?:can't start|error while \w+|failed)[: ]*(?P<msg>.*)",
       "A plugin did not work",
       "The plugin {name} failed: {msg}",
       "The plugin has an error, needs something that isn't installed, or was made for "
       "another version of the controller.",
       ["Switch it off in Settings › Plugins, then on again.",
        "Update the plugin, or ask its author (the bug report goes to them)."],
       "A plugin doesn't start"),
    # -- the system -----------------------------------------------------------------
    _r("disk_full", r"No space left on device",
       "The disk is full",
       "A file could not be written: there is no free space left.",
       "Logs, programs or system updates filled the disk (or the SD card / USB stick).",
       ["Delete old programs or reports you don't need.",
        "Run: df -h to see which disk is full."],
       "Still stuck?"),
    _r("permission",
       r"(?:PermissionError|Permission denied)(?:.*?'(?P<path>[^']+)')?",
       "A file could not be opened (permission)",
       "The controller was not allowed to open {path}.",
       "The file or its folder belongs to another user (often root, after running something "
       "with sudo).",
       ["Give it back to your user: sudo chown $USER {path}",
        "Don't run the controller with sudo."],
       "Still stuck?"),
    _r("missing_module",
       r"(?:ModuleNotFoundError|ImportError): No module named '(?P<module>[\w.]+)'",
       "A Python module is missing",
       "The controller (or a plugin) needs the Python module {module}, which isn't installed.",
       "It was not installed with the controller, or a system update removed it.",
       ["Install it: sudo apt install python3-{module} (Debian's package name may differ).",
        "For a plugin, reinstall the plugin (it installs what it needs)."],
       "A plugin doesn't start"),
    _r("bad_json", r"(?:JSONDecodeError|is not valid JSON|Expecting (?:value|property name))",
       "A settings file is damaged",
       "A settings file could not be read: it is not valid JSON.",
       "It was cut short (the power went off while it was written) or edited by hand.",
       ["The controller used safe defaults instead.",
        "Open the matching Settings page, check the values and Save: the file is written again."],
       "Still stuck?"),
]


# -- extra rules and problems: plugins, and what the app reports itself -------

_plugin_rules = {}          # plugin id -> [Rule]
_reported = []              # Findings reported while running (report())


def add_rule(rule):
    """A plugin's own known problem (context.add_problem_rule). Checked:
    a pattern that compiles, short texts, at most MAX_PLUGIN_RULES each."""
    if not isinstance(rule, Rule) or not rule.plugin:
        raise ValueError("A plugin rule needs its plugin's id.")
    _check_texts(rule.title, rule.what, rule.why, rule.fix)
    if not isinstance(rule.pattern, str) or not 0 < len(rule.pattern) <= 200:
        raise ValueError("A rule's pattern is 1 to 200 characters.")
    try:
        re.compile(rule.pattern)
    except re.error as exc:
        raise ValueError(f"The rule's pattern is not a valid regular expression ({exc}).") from None
    rules = _plugin_rules.setdefault(rule.plugin, [])
    if len(rules) >= MAX_PLUGIN_RULES:
        raise ValueError(f"At most {MAX_PLUGIN_RULES} rules per plugin.")
    rules.append(rule)


def remove_plugin(plugin_id):
    """A plugin stopped: its rules go (its reported problems stay in the log)."""
    _plugin_rules.pop(plugin_id, None)


def report(title, what, why="", fix=(), plugin="", where="", severity="warning"):
    """A problem the app or a plugin found itself, with its explanation:
    kept for the problem dialog and Settings › Logs (the newest
    MAX_REPORTED). Returns the Finding."""
    _check_texts(title, what, why, fix)
    finding = Finding(f"reported:{plugin or 'app'}:{title}", title, what, why, list(fix), where=str(where)[:200],
                      severity=severity if severity in ("error", "warning") else "warning", plugin=plugin)
    _reported.append(finding)
    del _reported[:-MAX_REPORTED]
    return finding


def reported():
    return list(_reported)


def clear_reported():
    _reported.clear()


def _check_texts(title, what, why, fix):
    for text in (title, what, why):
        if not isinstance(text, str) or len(text) > MAX_TEXT or "\x00" in text:
            raise ValueError(f"A problem's texts are at most {MAX_TEXT} characters.")
    if not title.strip():
        raise ValueError("A problem needs a title.")
    if isinstance(fix, str) or len(fix) > MAX_FIX_STEPS or any(
            not isinstance(step, str) or len(step) > MAX_TEXT for step in fix):
        raise ValueError(f"A fix is a list of at most {MAX_FIX_STEPS} short steps.")


# -- reading the log ---------------------------------------------------------------------

def all_rules():
    return list(RULES) + [rule for rules in _plugin_rules.values() for rule in rules]


def _fill(text, groups):
    try:
        return text.format_map(_Groups(groups))
    except (ValueError, IndexError):
        return text


class _Groups(dict):
    def __missing__(self, key):
        return "(unknown)"


def _plugin_of(text):
    for pattern in (_PLUGIN_LOGGER, _PLUGIN_PATH):
        match = pattern.search(text)
        if match:
            return match.group("id")
    return ""


# The controller's own folder, whatever it is called on this computer.
_ROOT = str(Path(__file__).resolve().parents[1])


def _in_repo(path):
    return path.startswith(_ROOT) or "/lyemna-controller/" in path or "\\lyemna-controller\\" in path


def _short_path(path):
    """A frame's file, from the controller's folder on (or its name)."""
    if path.startswith(_ROOT + "/") or path.startswith(_ROOT + "\\"):
        return path[len(_ROOT) + 1:].replace("\\", "/")
    for marker in ("/lyemna-controller/", "\\lyemna-controller\\"):
        if marker in path:
            return path.split(marker, 1)[1]
    return path.replace("\\", "/").rsplit("/", 1)[-1] if len(path) > 60 else path


def _from_rule(rule, match, index, line):
    groups = {k: v for k, v in match.groupdict().items() if v is not None}
    where = ""
    if "file" in groups and "line" in groups:
        where = f"{groups['file']}, line {groups['line']}"
    return Finding(rule.key, rule.title, _fill(rule.what, groups), _fill(rule.why, groups),
                   [_fill(step, groups) for step in rule.fix], where=where, lines=[index],
                   help=rule.help, severity=rule.severity,
                   # (A plugin named in the message: its id or name, see support.contact_for.)
                   plugin=rule.plugin or _plugin_of(line) or (groups.get("name", "") if rule.key == "plugin_failed"
                                                              else ""),
                   detail=line.strip()[:MAX_TEXT])


def _match(line, rules):
    for rule, pattern in rules:
        match = pattern.search(line)
        if match:
            return rule, match
    return None, None


def _traceback(lines, start, rules):
    """The block starting at lines[start] (the Traceback line): a Finding
    and the index after the block."""
    frames, k = [], start + 1
    while k < len(lines) and (lines[k].startswith((" ", "\t")) or not lines[k].strip()):
        frame = _FRAME.match(lines[k])
        if frame:
            frames.append((k, frame))
        k += 1
    error_index = k if k < len(lines) else len(lines) - 1
    error = lines[error_index].strip() if lines else ""
    # The place: the last frame in the controller or a plugin, else the last.
    mine = [f for f in frames if _in_repo(f[1].group("file")) or _PLUGIN_PATH.search(f[1].group("file"))]
    frame_index, frame = (mine or frames or [(None, None)])[-1]
    where = ""
    marked = [error_index]
    if frame is not None:
        func = frame.group("func") or ""
        where = f"{_short_path(frame.group('file'))}, line {frame.group('line')}" + (f" (in {func})" if func else "")
        marked = [frame_index] + ([frame_index + 1] if frame_index + 1 < error_index else []) + [error_index]
    plugin = _plugin_of(" ".join(f[1].group("file") for f in frames)) or _plugin_of(lines[start - 1] if start else "")
    rule, match = _match(error, rules)
    if rule is not None:
        finding = _from_rule(rule, match, error_index, error)
        finding.where = finding.where or where
        finding.lines = marked
        finding.plugin = finding.plugin or plugin
    elif frame is not None and frame.group("func") == "<module>" and frame_index == (mine or frames)[-1][0] \
            and (_in_repo(frame.group("file")) or plugin):
        # The error is in a file's top level: Python could not load it at all.
        name = _short_path(frame.group("file"))
        finding = Finding("code_load_error", f"A file of the {'plugin' if plugin else 'controller'} has an error",
                          f"Python could not load {name}: {error[:300]}",
                          "The file was changed (an edit by hand, an update that stopped half-way, a damaged "
                          "copy), and its code is no longer valid at the line below. Everything that needs "
                          "it can't start.",
                          ["If you or someone edited this file, undo the change (the line is shown below; "
                           "with git: git checkout -- " + name + ").",
                           "Otherwise install the controller (or the plugin) again, or update it.",
                           "Send the bug report if it came with an update: it holds the line."],
                          where=where, lines=marked, help="Still stuck?", plugin=plugin, detail=error[:MAX_TEXT])
    else:
        finding = Finding("unexpected_error", "Unexpected error",
                          f"The program stopped on an error it did not expect: {error[:300]}",
                          "This is a bug in the " + ("plugin." if plugin else "controller.") +
                          " The place in the code is shown below; the log has the whole story.",
                          ["Send a bug report (below): it holds the log, so it can be fixed.",
                           "Close and start the controller again if a screen stopped working.",
                           "If it happens after a change you made, undo that change for now."],
                          where=where, lines=marked, help="Still stuck?", plugin=plugin, detail=error[:MAX_TEXT])
    return finding, k + 1


def diagnose(lines, include_reported=True, include_generic=True):
    """Every known problem in `lines` (text lines of a log), in order, one
    per kind and place; then the problems reported while running. With
    include_generic, an ERROR / CRITICAL line no rule knows is listed too
    (as "An error was logged")."""
    rules = [(rule, rule.compiled()) for rule in all_rules()]
    found, seen = [], set()

    def add(finding):
        key = (finding.key, finding.where or finding.detail)
        if key not in seen:
            seen.add(key)
            found.append(finding)

    k = 0
    while k < len(lines):
        line = lines[k]
        if _TRACEBACK in line:
            finding, k = _traceback(lines, k, rules)
            add(finding)
            continue
        rule, match = _match(line, rules)
        if rule is not None:
            add(_from_rule(rule, match, k, line))
        elif include_generic and not (k + 1 < len(lines) and _TRACEBACK in lines[k + 1]):
            # (A line just before a traceback is told by the traceback.)
            level = _LEVEL.search(line[:60])
            if level and level.group("level") in ("ERROR", "CRITICAL"):
                message = line.split(": ", 1)[-1].strip()
                add(Finding("logged_error", "An error was logged", message[:MAX_TEXT],
                            "The controller wrote this error; it is not one of the known problems.",
                            ["Read the lines just before it in the log: they often say why.",
                             "If it stops something from working, send a bug report."],
                            lines=[k], help="Still stuck?", plugin=_plugin_of(line),
                            detail=line.strip()[:MAX_TEXT]))
        k += 1
    if include_reported:
        for finding in _reported:
            add(finding)
    return found


def native_crash(lines):
    """faulthandler's dump (app_log.last_native_crash) as a Finding, or
    None when there is none."""
    if not lines:
        return None
    fatal = next((i for i, line in enumerate(lines) if line.startswith("Fatal Python error")), None)
    if fatal is None:
        return None
    # faulthandler (all_threads) lists the other threads first, then the
    # one that crashed under "Current thread ...". Only that block says
    # where: a plugin's idle reader thread listed above it was once blamed
    # for a crash in the UI's own code.
    start, end = fatal, len(lines)
    current = next((i for i in range(fatal, len(lines)) if lines[i].startswith("Current thread")), None)
    if current is not None:
        start = current
        end = next((i for i in range(current + 1, len(lines))
                    if lines[i].startswith(("Thread 0x", "Extension modules")) or not lines[i].strip()),
                   len(lines))
    frames = [(i, m) for i, m in ((i, _FRAME.match(lines[i])) for i in range(start + 1, end)) if m]
    frame = frames[0] if frames else (None, None)
    where = ""
    marked = [fatal]
    if frame[1] is not None:
        where = f"{_short_path(frame[1].group('file'))}, line {frame[1].group('line')}"
        marked.append(frame[0])
    what = lines[fatal].split(":", 1)[-1].strip()
    plugin = _plugin_of(" ".join(lines[i] for i, _m in frames)) if frames else _plugin_of(" ".join(lines))
    return Finding("native_crash", "The controller closed by itself (a crash)",
                   f"The last session ended suddenly: {what}.",
                   "A part written in C (the 3D view, a graphics driver, a library) failed, so "
                   "Python could not catch it. The place below is the Python line that called it. "
                   "LinuxCNC itself and the machine's motion are separate programs: the E-stop "
                   "and the drives kept working.",
                   ["Start the controller again: your settings and programs are kept.",
                    "Send the bug report: it holds where it happened.",
                    "If it happens each time on the same page, avoid that page until it is fixed."],
                   where=where, lines=marked, help="Restarting the controller", plugin=plugin,
                   detail=lines[fatal][:MAX_TEXT])


START_MARK = "Controller started"


def last_session_lines(log_lines):
    """The log lines of the last session: after the last START_MARK."""
    starts = [i for i, line in enumerate(log_lines) if START_MARK in line]
    return list(log_lines[starts[-1]:]) if starts else list(log_lines)


def previous_session(native_lines, log_lines):
    """Why the last session ended without closing (app_log
    previous_session_crashed): (findings, lines to show). A native crash
    when faulthandler wrote one, then what the last session's log knows;
    with neither, the session was stopped from outside (killed, power)."""
    session = last_session_lines(log_lines)[-400:]
    findings = diagnose(session, include_reported=False)
    crash = native_crash(native_lines)
    if crash is not None:
        head = list(native_lines) + ["", "--- the log before it ---"]
        # The log's findings mark lines of `session`: shifted past the dump.
        moved = [dataclasses.replace(f, lines=[i + len(head) for i in f.lines]) for f in findings]
        return [crash] + moved, head + session
    if not findings:
        findings = [Finding(
            "not_closed", "The controller did not close normally last time",
            "The last session ended without the controller closing it.",
            "The computer lost power or was switched off, the program was stopped from outside "
            "(killed), or the system ran out of memory. Nothing in the log says more.",
            ["Close the controller with its own button before switching the computer off.",
             "If it happens while you work, send the bug report: it holds the log."],
            help="Restarting the controller", severity="warning")]
    return findings, session

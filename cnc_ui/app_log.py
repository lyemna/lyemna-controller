# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The controller's own log, and what is left after a crash. No Qt, so it
is set up before anything else and can be tested on its own
(docs/dev/logs-and-reports.md).

- Every `logging` record (the app's modules, the plugins'
  lyemna.plugins.<id> loggers, the Problems tab) goes to a rotating file,
  logs/lyemna.log in the state folder, and to an in-memory list
  (recent()) that Settings › Logs and the problem dialog show.
- An exception nobody caught (in a button, a timer, a thread) is logged
  with its traceback and handed to the UI (install_excepthook), so it can
  explain it instead of the app silently going on half broken.
- A native crash (a segfault in VTK or a driver) can't be caught: Python's
  faulthandler writes where it happened to logs/crash-native.log, and the
  session marker, left behind, says so at the next start
  (previous_session_crashed).
- The launcher (main.py) writes LinuxCNC's start output to
  logs/startup.log, so a start that failed can be explained too.

The state folder is private to the user (0700, files 0600): a log can hold
file names and machine details. Nothing here sends anything anywhere: a
bug report is the operator's own e-mail (support.py).
"""

import collections
import faulthandler
import json
import logging
import logging.handlers
import os
import sys
import threading
import time
from pathlib import Path

LOG_NAME = "lyemna.log"
NATIVE_CRASH_LOG = "crash-native.log"
STARTUP_LOG = "startup.log"
SESSION_FILE = "session.json"
UI_STARTED_FILE = "ui-started"
EXPLAINED_FILE = "start-explained"
MAX_LOG_BYTES = 1_000_000
LOG_BACKUPS = 4
RECENT_LINES = 2000
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_recent = collections.deque(maxlen=RECENT_LINES)
_recent_lock = threading.Lock()
_listeners = []
_native_file = None
_set_up = False


def state_dir():
    """The folder for logs and reports: $LYEMNA_STATE_DIR (tests), else
    %LOCALAPPDATA%\\Lyemna on Windows, else $XDG_STATE_HOME/lyemna
    (~/.local/state/lyemna). Made private to the user."""
    override = os.environ.get("LYEMNA_STATE_DIR")
    if override:
        base = Path(override)
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Lyemna"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "lyemna"
    base.mkdir(parents=True, exist_ok=True)
    _private(base, 0o700)
    return base


def logs_dir():
    path = state_dir() / "logs"
    path.mkdir(exist_ok=True)
    _private(path, 0o700)
    return path


def _private(path, mode):
    if os.name != "nt":
        try:
            os.chmod(path, mode)
        except OSError:
            pass


class _PrivateRotatingHandler(logging.handlers.RotatingFileHandler):
    """A rotating log whose files only the user can read."""

    def _open(self):
        stream = super()._open()
        _private(self.baseFilename, 0o600)
        return stream


class _RecentHandler(logging.Handler):
    """Keeps the last RECENT_LINES records as text, and tells listeners
    (the Logs page) about each new one."""

    def emit(self, record):
        try:
            line = self.format(record)
        except Exception:  # noqa: BLE001 - a log line must never raise
            line = f"{record.levelname} {record.name}: (unprintable message)"
        entry = (record.levelno, line)
        with _recent_lock:
            _recent.append(entry)
            listeners = list(_listeners)
        for listener in listeners:
            try:
                listener(entry)
            except Exception:  # noqa: BLE001 - a listener can't break logging
                pass


def setup(level=logging.INFO, to_stderr=True):
    """Log to the file and the recent list (once per process). Also
    faulthandler for native crashes. Returns the log file's path."""
    global _set_up, _native_file
    path = logs_dir() / LOG_NAME
    if _set_up:
        return path
    _set_up = True
    root = logging.getLogger()
    root.setLevel(level)
    formatter = logging.Formatter(FORMAT, DATE_FORMAT)
    try:
        handler = _PrivateRotatingHandler(path, maxBytes=MAX_LOG_BYTES, backupCount=LOG_BACKUPS,
                                          encoding="utf-8")
        handler.setFormatter(formatter)
        root.addHandler(handler)
    except OSError as exc:      # a read-only home: the app still runs
        sys.stderr.write(f"lyemna: no log file ({exc})\n")
    recent_handler = _RecentHandler()
    recent_handler.setFormatter(formatter)
    root.addHandler(recent_handler)
    if to_stderr and not any(isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
                             for h in root.handlers):
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        stream.setLevel(logging.WARNING)
        root.addHandler(stream)
    try:
        native = logs_dir() / NATIVE_CRASH_LOG
        _native_file = open(native, "a", encoding="utf-8")  # noqa: SIM115 - kept open for faulthandler
        _private(native, 0o600)
        faulthandler.enable(file=_native_file, all_threads=True)
    except (OSError, RuntimeError):
        pass
    return path


def recent(min_level=logging.NOTSET, limit=RECENT_LINES):
    """The last `limit` log lines of this run at `min_level` or above:
    [(levelno, text)], oldest first."""
    with _recent_lock:
        entries = [e for e in _recent if e[0] >= min_level]
    return entries[-limit:]


def recent_lines(min_level=logging.NOTSET, limit=RECENT_LINES):
    """recent() as text lines: a record with a traceback is several lines,
    which is how diagnosis reads it (the frame and the error each marked)."""
    out = []
    for _level, text in recent(min_level, limit):
        out.extend(text.splitlines() or [""])
    return out[-limit:]


def add_listener(callback):
    """callback((levelno, text)) for each new record (any thread)."""
    with _recent_lock:
        _listeners.append(callback)


def remove_listener(callback):
    with _recent_lock:
        if callback in _listeners:
            _listeners.remove(callback)


def read_tail(path, max_bytes=200_000):
    """The end of a text file as lines ([] when there is none)."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            data = handle.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").splitlines()
    return lines[1:] if size > max_bytes and lines else lines


# -- exceptions nobody caught ------------------------------------------------

def install_excepthook(on_error=None):
    """Log every uncaught exception (main thread and threads) with its
    traceback; on_error(text) then lets the UI explain it. The app goes
    on: an error in one button must not take the machine's screen away."""
    log = logging.getLogger("lyemna.crash")

    def hook(kind, value, tb):
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, value, tb)
            return
        log.critical("Unexpected error: %s: %s", kind.__name__, value, exc_info=(kind, value, tb))
        if on_error is not None:
            try:
                on_error(format_exception(kind, value, tb))
            except Exception:  # noqa: BLE001 - never loop in the hook
                pass

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        hook(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = hook
    threading.excepthook = thread_hook
    return hook


def format_exception(kind, value, tb):
    import traceback  # noqa: PLC0415

    return "".join(traceback.format_exception(kind, value, tb))


# -- sessions: was the last one ended by a crash? --------------------------------

def _pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        return False        # no cheap check: a stale marker counts as ended
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def previous_session_crashed():
    """The last session's marker when it was left behind by a process
    that is gone (a crash, a kill, the power cut): {"pid", "started",
    "version"}; None after a clean exit (or with another run still open)."""
    path = state_dir() / SESSION_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or _pid_alive(data.get("pid")):
        return None
    return {"pid": data.get("pid"), "started": str(data.get("started", ""))[:40],
            "version": str(data.get("version", ""))[:40]}


SESSION_MARK = "=== session "


def begin_session(version=""):
    started = time.strftime(DATE_FORMAT)
    _write_private(state_dir() / SESSION_FILE,
                   json.dumps({"pid": os.getpid(), "started": started, "version": version}))
    # faulthandler's file is kept across runs: a mark, so a crash's dump
    # is told apart from older ones (last_native_crash).
    if _native_file is not None:
        try:
            _native_file.write(f"{SESSION_MARK}{os.getpid()} {started} ===\n")
            _native_file.flush()
        except (OSError, ValueError):
            pass


def end_session():
    try:
        (state_dir() / SESSION_FILE).unlink()
    except OSError:
        pass


def mark_ui_started():
    """The UI is up: the launcher then knows a later LinuxCNC exit is not
    a failed start."""
    _write_private(state_dir() / UI_STARTED_FILE, str(os.getpid()))


def clear_ui_started():
    try:
        (state_dir() / UI_STARTED_FILE).unlink()
    except OSError:
        pass


def mark_explained():
    """The UI process already showed why the start failed: the launcher
    then doesn't show it a second time."""
    _write_private(state_dir() / EXPLAINED_FILE, str(os.getpid()))


def clear_explained():
    try:
        (state_dir() / EXPLAINED_FILE).unlink()
    except OSError:
        pass


def explained():
    return (state_dir() / EXPLAINED_FILE).is_file()


def ui_started():
    return (state_dir() / UI_STARTED_FILE).is_file()


def last_native_crash():
    """What faulthandler wrote in the last session (after its mark): the
    native crash's thread stacks, or [] when it wrote nothing."""
    lines = read_tail(logs_dir() / NATIVE_CRASH_LOG, 60_000)
    marks = [i for i, line in enumerate(lines) if line.startswith(SESSION_MARK)]
    tail = lines[marks[-1] + 1:] if marks else lines
    return [line for line in tail if line.strip()]


def write_private(path, text):
    """Atomically, readable by the user only (for other modules' files in
    the state folder)."""
    _write_private(path, text)


def _write_private(path, text):
    """Atomically, readable by the user only."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(tmp, path)

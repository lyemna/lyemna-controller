# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""`python3 main.py [ini]` on a LinuxCNC computer: start `linuxcnc ini`
and keep what it prints, so a failed start is explained by the
controller's own problem dialog (main.py) instead of LinuxCNC's.

LinuxCNC's script checks `tty -s`: without a terminal it hides its output
in temporary files and shows its own Tk error window. Run under a pty it
prints everything (HAL errors included) to us; we pass it on to the
terminal, keep it in logs/startup.log (private) and in memory for
diagnosis. Ctrl+C still reaches LinuxCNC (same process group); this
process ignores it and waits for LinuxCNC to clean up. No Qt.

`linuxcnc ini` started directly is not caught here: the next start still
finds a crash of the screen (app_log's session marker).
"""

import os
import re
import select
import signal
import subprocess
import sys
from collections import deque

from . import app_log

KEEP_LINES = 3000                # in memory, for diagnosis
STARTUP_LOG_MAX = 2_000_000      # bytes in logs/startup.log, then it stops growing
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")


def clean_line(text):
    """A terminal line as plain text: no colour codes, no carriage returns."""
    return _ANSI.sub("", text).replace("\r", "")


class Capture:
    """Bytes from the pty -> complete text lines (the last KEEP_LINES),
    and the startup log file (capped)."""

    def __init__(self, log_file=None):
        self.lines = deque(maxlen=KEEP_LINES)
        self._partial = b""
        self._log = log_file
        self._written = 0

    def feed(self, data):
        if self._log is not None and self._written < STARTUP_LOG_MAX:
            chunk = data[:STARTUP_LOG_MAX - self._written]
            try:
                self._log.write(chunk)
                self._log.flush()
                self._written += len(chunk)
            except OSError:
                self._log = None
        data = self._partial + data
        *complete, self._partial = data.split(b"\n")
        for raw in complete:
            self.lines.append(clean_line(raw.decode("utf-8", "replace")))

    def finish(self):
        if self._partial:
            self.lines.append(clean_line(self._partial.decode("utf-8", "replace")))
            self._partial = b""
        return list(self.lines)


def _open_startup_log():
    path = app_log.logs_dir() / app_log.STARTUP_LOG
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.chmod(path, 0o600)   # an older file made with wider rights
        return os.fdopen(fd, "wb")
    except OSError:
        return None


def run(command, cwd=None, echo=True):
    """Run `command` (a list, no shell) on a pty; returns (exit code,
    its output lines). Its output is shown on our terminal too."""
    import pty  # noqa: PLC0415 - Linux only; main.py calls this only there

    master, slave = pty.openpty()
    log = _open_startup_log()
    capture = Capture(log)
    try:
        proc = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, cwd=cwd)  # noqa: S603
    except OSError:
        os.close(master)
        os.close(slave)
        if log is not None:
            log.close()
        raise
    os.close(slave)
    # Ctrl+C in the terminal goes to LinuxCNC too, which shuts down
    # cleanly; this process waits for that and must not die first.
    old = signal.signal(signal.SIGINT, signal.SIG_IGN)
    out = getattr(sys.stdout, "buffer", None) if echo else None
    try:
        while True:
            ready, _w, _x = select.select([master], [], [], 0.5)
            if ready:
                try:
                    data = os.read(master, 65536)
                except OSError:     # EIO: every writer has closed the pty
                    data = b""
                if not data:
                    break
                capture.feed(data)
                if out is not None:
                    try:
                        out.write(data)
                        out.flush()
                    except OSError:
                        out = None
            elif proc.poll() is not None:
                # LinuxCNC is gone; a left-over child may still hold the
                # pty open, which must not keep us here.
                break
        code = proc.wait()
    finally:
        signal.signal(signal.SIGINT, old)
        os.close(master)
        if log is not None:
            log.close()
    return code, capture.finish()

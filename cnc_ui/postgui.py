# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Runs the ini's [HAL]POSTGUI_HALFILE entries once the UI is up.

LinuxCNC itself never loads POSTGUI_HALFILE - each GUI does, after it has
created its own HAL pins (AXIS: /usr/bin/axis, `postgui_halfile`). Without
this, a pendant or anything else netted to the UI's pins (lyemna-ui.*) is
simply never loaded.

Files run in ini order, one at a time (a later file may net pins a
previous one created), via `halcmd -i <ini> -f <file>` - or `haltcl` for
.tcl files - exactly as AXIS does. QProcess keeps the UI responsive while
a file waits on e.g. `loadusr -W`.
"""

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

log = logging.getLogger(__name__)

try:
    import linuxcnc
except ImportError:  # no LinuxCNC on this machine
    linuxcnc = None


def postgui_halfiles(ini_path):
    """All [HAL]POSTGUI_HALFILE values, in ini order (there may be several)."""
    if linuxcnc is None:
        return []
    try:
        return list(linuxcnc.ini(str(ini_path)).findall("HAL", "POSTGUI_HALFILE") or [])
    except Exception as exc:  # linuxcnc.ini raises a bare Exception on a bad path
        log.warning("could not read POSTGUI_HALFILE from %s: %s", ini_path, exc)
        return []


class PostGuiHalRunner(QObject):
    # One human-readable line per failure (missing file, halcmd error...).
    failed = Signal(str)
    finished = Signal()

    def __init__(self, ini_path, parent=None):
        super().__init__(parent)
        self._ini_path = Path(ini_path)
        self._queue = []
        self._proc = None

    def start(self):
        self._queue = postgui_halfiles(self._ini_path)
        self._run_next()

    def _run_next(self):
        if not self._queue:
            self._proc = None
            self.finished.emit()
            return
        name = self._queue.pop(0)
        # Relative paths resolve against the ini's directory, as for HALFILE.
        path = Path(name)
        if not path.is_absolute():
            path = self._ini_path.parent / path
        if not path.exists():
            self.failed.emit(f"POSTGUI_HALFILE not found: {name}")
            self._run_next()
            return

        if path.suffix.lower() == ".tcl":
            program, args = "haltcl", ["-i", str(self._ini_path), str(path)]
        else:
            program, args = "halcmd", ["-i", str(self._ini_path), "-f", str(path)]

        proc = QProcess(self)
        proc.setWorkingDirectory(str(self._ini_path.parent))
        # Forwarded, not captured: programs a HAL file starts with
        # `loadusr` (e.g. pendant.py) inherit these channels and outlive
        # halcmd. Through a pipe, their next print after halcmd exits would
        # hit a closed pipe and kill them (BrokenPipeError). AXIS likewise
        # lets them write to its own terminal.
        proc.setProcessChannelMode(QProcess.ForwardedChannels)
        proc.finished.connect(lambda code, status, p=proc, n=name: self._on_finished(p, n, code, status))
        proc.errorOccurred.connect(lambda err, p=proc, n=name: self._on_error(p, n, err))
        self._proc = proc
        log.info("loading POSTGUI_HALFILE %s", path)
        proc.start(program, args)

    def _on_finished(self, proc, name, code, status):
        if status != QProcess.NormalExit or code != 0:
            # halcmd's own message went to the terminal/log (see above).
            self.failed.emit(
                f"POSTGUI_HALFILE {name} failed (exit code {code}) - see the LinuxCNC terminal output"
            )
        proc.deleteLater()
        self._run_next()

    def _on_error(self, proc, name, error):
        # Only FailedToStart needs handling here; other errors are followed
        # by finished(), which reports them.
        if error == QProcess.FailedToStart:
            self.failed.emit(f"POSTGUI_HALFILE {name}: could not start {proc.program()}")
            proc.deleteLater()
            self._run_next()

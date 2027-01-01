# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Simulator only: keep the tool where it was between sessions.

A real LinuxCNC session (sim included) always starts with every joint at
0, so after a restart the tool shows at machine 0,0,0 rather than where it
was left. With lyemna_sim_restore.hal loaded, this module saves the
machine position on exit and feeds it back into the sim's position-hold
loop on the next start (see that file for the HAL side).

Everything here is a no-op unless the J<n>_restore pins exist, i.e. only
for a config that loads lyemna_sim_restore.hal - never on real hardware,
where the controller can't know the tool wasn't moved while it was off.
"""

import json
import logging
from pathlib import Path

from PySide6.QtCore import QTimer

log = logging.getLogger(__name__)

try:
    import hal
    import linuxcnc
except ImportError:  # no LinuxCNC on this machine
    hal = None
    linuxcnc = None

_JOINTS = 3
# How long the restore mux stays selected - many servo periods (1 ms).
_RESTORE_PULSE_MS = 100


def _state_file(ini_path):
    ini_path = Path(ini_path)
    return ini_path.with_name(ini_path.stem + ".position")


def available():
    if hal is None:
        return False
    try:
        hal.get_value("J0_restore.sel0")
    except Exception:  # hal raises a bare RuntimeError for a missing pin
        return False
    return True


def save(ini_path, position):
    """Store the machine position (x, y, z) for the next start."""
    if not available():
        return
    path = _state_file(ini_path)
    try:
        path.write_text(json.dumps({"machine": [float(v) for v in position[:_JOINTS]]}))
    except OSError as exc:
        log.warning("could not save sim position to %s: %s", path, exc)


def restore(ini_path):
    """Put the sim's joints back at the saved machine position. Must run
    while the machine is off (the hold loop only applies then) - i.e.
    right after connecting at startup."""
    if not available():
        return
    path = _state_file(ini_path)
    try:
        values = json.loads(path.read_text())["machine"]
        values = [float(v) for v in values[:_JOINTS]]
    except FileNotFoundError:
        return
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("ignoring unreadable sim position file %s: %s", path, exc)
        return
    if len(values) != _JOINTS:
        return
    values = _clamp_to_limits(ini_path, values)

    try:
        for joint, value in enumerate(values):
            hal.set_p(f"J{joint}_restore.in1", repr(value))
            hal.set_p(f"J{joint}_restore.sel0", "1")
    except Exception as exc:
        log.warning("could not restore sim position: %s", exc)
        _release()
        return
    QTimer.singleShot(_RESTORE_PULSE_MS, _release)


def _clamp_to_limits(ini_path, values):
    """Keep a saved position inside the ini's current [JOINT_n] limits -
    after the machine size changes in the ini, last session's position
    may no longer be on the machine at all."""
    try:
        ini = linuxcnc.ini(str(ini_path))
    except Exception as exc:  # linuxcnc.ini raises a bare Exception
        log.warning("could not read joint limits from %s: %s", ini_path, exc)
        return values
    clamped = []
    for joint, value in enumerate(values):
        try:
            lo = float(ini.find(f"JOINT_{joint}", "MIN_LIMIT"))
            hi = float(ini.find(f"JOINT_{joint}", "MAX_LIMIT"))
        except (TypeError, ValueError):
            clamped.append(value)
            continue
        clamped.append(min(max(value, lo), hi))
    return clamped


def _release():
    for joint in range(_JOINTS):
        try:
            hal.set_p(f"J{joint}_restore.sel0", "0")
        except Exception as exc:
            log.warning("could not release J%d_restore: %s", joint, exc)

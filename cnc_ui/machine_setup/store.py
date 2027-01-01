# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Writing a machine configuration, and which one the controller starts
with (no Qt).

A configuration from the wizard goes to `machines/<name>/` beside
main.py, with its own subroutines folder (the settings files the
controller writes for M6, TLS and probing stay that machine's). The
simulator, lyemna_machine.ini and any other configuration are never
written. A file that is there already is kept as `.bak` first, and every
file is written atomically.

The start configuration is in the state folder (app_log.state_dir()),
`machine.json`: {"start_ini": path, "chosen": true}. "chosen" is set by
any answer to the welcome (Set up, Open, Simulator), so it shows once.
`python3 main.py other.ini` still wins over it."""

import json
import os
import shutil
from pathlib import Path

from .. import app_log
from ..hal_graph import write_atomic
from . import generate

MACHINES_DIR = "machines"
STATE_FILE = "machine.json"
SWITCH_FILE = "machine_switch"
MAX_STATE_BYTES = 10_000


def app_dir():
    return Path(__file__).resolve().parents[2]


def machine_folder(profile, base=None):
    return Path(base or app_dir()) / MACHINES_DIR / generate.slug(profile["name"])


def existing(profile, base=None):
    """The ini a profile would replace, or None."""
    folder = machine_folder(profile, base)
    ini = folder / f"{generate.slug(profile['name'])}.ini"
    return ini if ini.is_file() else None


def write(profile, base=None):
    """Write the configuration of `profile`; its ini's path. Raises
    generate.GenerateError (the profile) or OSError (the disk)."""
    base = Path(base or app_dir())
    texts = generate.files(profile, base)
    folder = machine_folder(profile, base)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "subroutines").mkdir(exist_ok=True)
    for name, text in texts.items():
        path = folder / name
        if path.is_file():
            try:
                same = path.read_text(encoding="utf-8") == text
            except (OSError, UnicodeDecodeError):
                same = False
            if same:
                continue
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        write_atomic(path, text)
    # LinuxCNC wants its tool table and parameter file to exist.
    stem = generate.slug(profile["name"])
    for name in ("tool.tbl", f"{stem}.var"):
        if not (folder / name).exists():
            write_atomic(folder / name, "")
    return folder / f"{stem}.ini"


# -- the start configuration --------------------------------------------------------

def _state_path():
    return app_log.state_dir() / STATE_FILE


def _read_state():
    path = _state_path()
    try:
        if path.stat().st_size > MAX_STATE_BYTES:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(data):
    path = _state_path()
    write_atomic(path, json.dumps(data, indent=2) + "\n")
    if os.name != "nt":
        os.chmod(path, 0o600)


def start_ini():
    """The ini chosen last, when it is still there; else None."""
    value = _read_state().get("start_ini")
    if not isinstance(value, str) or not value.lower().endswith(".ini"):
        return None
    path = Path(value)
    return path if path.is_absolute() and path.is_file() else None


def chosen():
    """Whether the welcome has been answered (it shows only before)."""
    return _read_state().get("chosen") is True


def set_start_ini(path):
    """Start with `path` from now on (None: the simulator)."""
    data = _read_state()
    data["start_ini"] = str(Path(path).resolve()) if path else ""
    data["chosen"] = True
    _write_state(data)


def set_chosen():
    data = _read_state()
    data["chosen"] = True
    _write_state(data)


# -- switching now (the launcher starts LinuxCNC again) -------------------------------

def request_switch(path):
    """Ask the launcher (main.py, parent of `linuxcnc`) to start `path`
    once this session has closed."""
    write_atomic(app_log.state_dir() / SWITCH_FILE, str(Path(path).resolve()) + "\n")


def take_switch():
    """The ini to start next, once (the request is removed); None if none."""
    path = app_log.state_dir() / SWITCH_FILE
    try:
        text = path.read_text(encoding="utf-8")[:4096].strip()
        path.unlink()
    except OSError:
        return None
    ini = Path(text)
    return ini if ini.is_absolute() and ini.suffix.lower() == ".ini" and ini.is_file() else None

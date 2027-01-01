# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Install the CAD kernel for this plugin: a venv in the plugin's data
folder (plugins/.cad_kernel.data/venv) with the pinned packages of
requirements-cad.txt, checked by hash and without any unpinned dependency. No Qt; the page runs it on a
background thread and shows its lines.

The kernel is about 950 MB on disk (measured on a Pi 5, aarch64: VTK
9.6.2 640 MB, which OCP needs, the app's own VTK isn't touched; OCP and its
libraries 270 MB; pip). Install refuses to start without REQUIRED_FREE_MB
free, so a full disk can't break the controller's own files.

pip runs at low CPU and disk priority (nice / ionice on Linux, below
normal on Windows): unpacking ~1 GB on an SD card would otherwise slow the
controller.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from .client import DATA, VENV, venv_python

HERE = Path(__file__).resolve().parent
REQUIREMENTS = HERE / "requirements-cad.txt"
# Install Kernel (a venv for the controller's user) is offered on Windows
# only. On Linux the kernel is installed once for the machine by the
# administrator (sudo tools/install_cad_kernel.py, /opt/lyemna/cad-kernel,
# client.SYSTEM_KERNEL): operators never download or install code.
USER_INSTALL = os.name == "nt"
STEP_TIMEOUT = 1800     # s: a slow connection on the Pi
# The kernel's ~950 MB, pip's temporary copies, and room left for the
# controller (programs, logs, settings).
REQUIRED_FREE_MB = 2000


def free_mb(folder):
    """Free space where the kernel goes, in MB (None if unknown)."""
    try:
        return shutil.disk_usage(folder).free / 1e6
    except OSError:
        return None


def _gentle(command):
    """`command` at low CPU and disk priority (Linux: ionice idle class,
    nice 10, when those tools exist)."""
    if sys.platform == "win32":
        return command
    prefix = []
    if shutil.which("ionice"):
        prefix += ["ionice", "-c", "3"]
    if shutil.which("nice"):
        prefix += ["nice", "-n", "10"]
    return prefix + command


def _run(command, report):
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
             if sys.platform == "win32" else 0)
    process = subprocess.Popen(_gentle(command), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               creationflags=flags)
    for raw in process.stdout:
        line = raw.decode("utf-8", "replace").strip()
        if line:
            report(line[:200])
    if process.wait(timeout=STEP_TIMEOUT) != 0:
        raise RuntimeError(f"{Path(command[0]).name} {command[1]} {command[2]} failed (exit {process.returncode}).")


def install(report, venv=VENV):
    """Make the venv and install the kernel; `report(text)` gets progress
    lines. Raises RuntimeError on failure (a half-made venv is removed)."""
    venv = Path(venv)
    if venv.resolve().parent != DATA.resolve():
        raise RuntimeError("The kernel's venv must be in the plugin's data folder.")
    free = free_mb(DATA.parent)
    if free is not None and free < REQUIRED_FREE_MB:
        raise RuntimeError(
            f"Not enough free disk space: the kernel needs {REQUIRED_FREE_MB / 1000:.0f} GB free, "
            f"there is {free / 1000:.1f} GB. Delete old programs or STEP files first.")
    DATA.mkdir(parents=True, exist_ok=True)
    python = venv_python(venv)
    try:
        if not python.is_file():
            report("Creating the kernel's Python environment…")
            _run([sys.executable, "-m", "venv", str(venv)], report)
        report("Downloading and checking the kernel (about 1 GB on disk, several minutes)…")
        _run([str(python), "-m", "pip", "install", "--no-deps", "--require-hashes",
              "--disable-pip-version-check", "--no-input", "-r", str(REQUIREMENTS)], report)
    except Exception:
        shutil.rmtree(venv, ignore_errors=True)
        raise
    report("The kernel is installed.")


def remove(venv=VENV):
    venv = Path(venv)
    if venv.resolve().parent == DATA.resolve() and venv.name == "venv":
        shutil.rmtree(venv, ignore_errors=True)

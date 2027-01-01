#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Install the CAD Kernel plugin's kernel once for the whole machine (Linux).

    sudo python3 tools/install_cad_kernel.py            # install or update
    sudo python3 tools/install_cad_kernel.py --remove   # remove it

The kernel (OCP, the OpenCASCADE bindings, and the VTK 9.6.2 it needs, as
pinned with hashes in builtin_plugins/cad_kernel/requirements-cad.txt) goes
to /opt/lyemna/cad-kernel with `pip install --target`, for the system
Python (/usr/bin/python3). Not a venv, and not into the system Python's
own packages:
- Debian's Python is "externally managed" (PEP 668): pip won't install
  into it, and Debian has no OCP package;
- installed there, pip's VTK 9.6.2 would be imported before Debian's
  python3-vtk9 (9.3) and break the controller's 3D view.
A --target folder is on nobody's import path: only the kernel's worker
process adds it to its own (client.find_kernel, worker.use_kernel_path).

The folder is owned by root and read-only for everyone else, so the
controller's user can't change code the worker loads; the plugin refuses a
folder that isn't (client.root_only). pip runs isolated (no user config,
no cache), with --require-hashes and --no-deps: nothing unpinned comes in.
The new kernel is built in a temporary folder next to the old one, tested
(OCP builds a box, VTK is 9.6.2), and only then put in place, so a failed
install or update leaves the machine as it was.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = ROOT / "builtin_plugins" / "cad_kernel" / "requirements-cad.txt"
TARGET = Path("/opt/lyemna/cad-kernel")      # client.SYSTEM_KERNEL
MARKER = "kernel.json"                       # client.SYSTEM_MARKER
REQUIRED_FREE_MB = 2000                      # ~1 GB kernel + pip's unpacking
STEP_TIMEOUT = 3600

# Run in the new folder, with nothing else on the path: proves the kernel
# loads from there alone, and that its VTK is the one OCP needs.
_SELF_TEST = """
import sys
sys.path.insert(0, sys.argv[1])
import vtk
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
props = GProp_GProps()
BRepGProp.VolumeProperties_s(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), props)
assert abs(props.Mass() - 6000.0) < 1e-6, props.Mass()
version = vtk.vtkVersion.GetVTKVersion()
assert version == "9.6.2", version
print("kernel OK: OCP box volume", props.Mass(), "- VTK", version)
"""


def _run(command):
    print("+", " ".join(command), flush=True)
    done = subprocess.run(command, timeout=STEP_TIMEOUT, env=_clean_env())
    if done.returncode != 0:
        raise SystemExit(f"Failed ({done.returncode}): {' '.join(command[:4])} …")


def _clean_env():
    """pip ignores the caller's PIP_* / PYTHON* settings and config files."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
    env["PIP_CONFIG_FILE"] = os.devnull
    return env


def _lock_down(folder):
    """root:root, directories 755 and files 644 (755 if executable)."""
    for path in [folder, *folder.rglob("*")]:
        if path.is_symlink():
            continue  # pip doesn't make any; never follow one as root
        os.chown(path, 0, 0)
        if path.is_dir():
            os.chmod(path, 0o755)
        else:
            os.chmod(path, 0o755 if os.stat(path).st_mode & 0o111 else 0o644)


def _python_version():
    return f"{sys.version_info[0]}.{sys.version_info[1]}"


def _check_network(host="pypi.org"):
    """Fail early, in plain words, when PyPI can't be reached (no network,
    a phone hotspot that dropped, DNS down), instead of pip's retries."""
    try:
        socket.getaddrinfo(host, 443)
    except OSError as exc:
        raise SystemExit(
            f"Can't reach {host} ({exc}). Check the internet connection (on a phone "
            "hotspot: is it still on?), then run this again.") from None


def install():
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    os.chown(TARGET.parent, 0, 0)
    os.chmod(TARGET.parent, 0o755)
    free = shutil.disk_usage(TARGET.parent).free / 1e6
    if free < REQUIRED_FREE_MB:
        raise SystemExit(f"Not enough free space in {TARGET.parent}: {free / 1000:.1f} GB, "
                         f"{REQUIRED_FREE_MB / 1000:.0f} GB needed.")
    _check_network()
    staging = Path(tempfile.mkdtemp(prefix=".cad-kernel.new-", dir=TARGET.parent))
    try:
        _run([sys.executable, "-I", "-m", "pip", "install", "--isolated", "--no-cache-dir",
              "--disable-pip-version-check", "--no-input", "--no-deps", "--require-hashes",
              "--only-binary", ":all:", "--target", str(staging), "-r", str(REQUIREMENTS)])
        (staging / MARKER).write_text(json.dumps({
            "python": _python_version(),
            "requirements": REQUIREMENTS.name,
        }, indent=2) + "\n", encoding="utf-8")
        _lock_down(staging)
        _run([sys.executable, "-I", "-c", _SELF_TEST, str(staging)])
        old = TARGET.with_name(".cad-kernel.old")
        shutil.rmtree(old, ignore_errors=True)
        if TARGET.exists():
            TARGET.rename(old)
        staging.rename(TARGET)
        shutil.rmtree(old, ignore_errors=True)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    print(f"The CAD kernel is installed in {TARGET} for Python {_python_version()}.")
    print("Restart the controller; the CAD Kernel plugin uses it on its own.")


def remove():
    if TARGET.exists():
        shutil.rmtree(TARGET)
        print(f"Removed {TARGET}.")
    else:
        print(f"{TARGET} isn't installed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--remove", action="store_true", help="remove the machine-wide kernel")
    args = parser.parse_args()
    if sys.platform != "linux":
        raise SystemExit("This installs the kernel for a Linux machine; on Windows use Install Kernel.")
    if os.geteuid() != 0:
        raise SystemExit("Run it as root: sudo python3 tools/install_cad_kernel.py")
    if not REQUIREMENTS.is_file():
        raise SystemExit(f"{REQUIREMENTS} is missing.")
    remove() if args.remove else install()


if __name__ == "__main__":
    main()

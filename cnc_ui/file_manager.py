# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Filesystem side of the Load File browser: the nc_files folder, USB
drives, and the file operations the browser offers (new folder/file,
rename, delete, copy between the two, eject).

Every path handed in is checked to stay inside its root (nc_files or the
USB drive's mount point), and every new name is validated, so a crafted
name like "../../etc" or a symlink can't reach outside those folders.
No Qt here, so it's testable on its own (tests/test_file_manager.py).
"""

import ctypes
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

GCODE_EXTENSIONS = (".ngc", ".nc", ".gcode", ".tap")
# Drawings the Help page shows (Help > Drawings).
DRAWING_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".svg")
DEFAULT_EXTENSION = ".ngc"

_MAX_NAME_LENGTH = 255
# Not allowed in names on FAT/exFAT USB sticks (nor on Windows), plus the
# path separators - the browser only ever names one path component.
_FORBIDDEN_CHARS = set('<>:"/\\|?*')
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
# Linux automount locations (udisks2: /media/<user>/<label>, older or
# other setups: /media/<label>, /run/media/<user>/<label>).
_LINUX_USB_MOUNT_PREFIXES = ("/media/", "/run/media/")
_DEVICE_PATTERN = re.compile(r"^/dev/[A-Za-z0-9/_.-]+$")
_WINDOWS_DRIVE_PATTERN = re.compile(r"^[A-Z]:\\$")
_EJECT_TIMEOUT_S = 30


def default_nc_root():
    """The machine's program folder (nc_files next to the ini)."""
    return Path.cwd() / "nc_files"


def default_step_root():
    """ncCam's part folder (step_files next to the ini): the STEP files to
    turn into programs, kept apart from the programs in nc_files."""
    return Path.cwd() / "step_files"


def default_drawings_root():
    """The part drawings the Help page opens (drawings next to the ini),
    kept apart from the programs in nc_files."""
    return Path.cwd() / "drawings"


def is_gcode(path):
    return Path(path).suffix.lower() in GCODE_EXTENSIONS


def validate_name(name):
    """The trimmed `name` when it's a valid single file/folder name,
    otherwise ValueError with a message fit to show the operator."""
    name = (name or "").strip()
    if not name:
        raise ValueError("The name is empty.")
    if name in (".", ".."):
        raise ValueError(f'"{name}" is not a valid name.')
    if len(name) > _MAX_NAME_LENGTH:
        raise ValueError(f"The name is longer than {_MAX_NAME_LENGTH} characters.")
    bad = sorted({c for c in name if c in _FORBIDDEN_CHARS or ord(c) < 32})
    if bad:
        shown = " ".join(c if ord(c) >= 32 else "control character" for c in bad)
        raise ValueError(f"The name can't contain: {shown}")
    if name.endswith("."):
        raise ValueError("The name can't end with a dot.")
    if name.split(".")[0].upper() in _WINDOWS_RESERVED:
        raise ValueError(f'"{name}" is a reserved name.')
    return name


def ensure_inside(root, path):
    """`path` resolved, provided it is `root` or lies under it (symlinks
    followed); otherwise PermissionError."""
    root = Path(root).resolve()
    resolved = Path(path).resolve()
    if resolved != root and root not in resolved.parents:
        raise PermissionError(f"{path} is outside {root}.")
    return resolved


@dataclass(frozen=True)
class Entry:
    path: Path
    is_dir: bool
    size: int


def list_folder(root, folder, show_all=False, extensions=GCODE_EXTENSIONS, folders=True):
    """Sub-folders (unless not `folders`) then the files of `folder`
    (inside `root`) with one of `extensions` (G-code by default), each
    group sorted by name; other files only with `show_all`. Hidden
    entries (dot-files) are skipped, as are entries that resolve outside
    `root`."""
    show_folders = folders
    folder = ensure_inside(root, folder)
    wanted = tuple(e.lower() for e in extensions)
    folders, files = [], []
    for child in folder.iterdir():
        if child.name.startswith("."):
            continue
        try:
            ensure_inside(root, child)
            if child.is_dir():
                if show_folders:
                    folders.append(Entry(child, True, 0))
            elif child.is_file() and (show_all or child.suffix.lower() in wanted):
                files.append(Entry(child, False, child.stat().st_size))
        except OSError:  # PermissionError included: unreadable or escaping
            continue
    key = lambda e: e.path.name.lower()
    return sorted(folders, key=key) + sorted(files, key=key)


def create_folder(root, folder, name):
    target = ensure_inside(root, folder) / validate_name(name)
    target.mkdir()  # FileExistsError if taken
    return target


def create_file(root, folder, name):
    """New empty G-code file; DEFAULT_EXTENSION is added to a bare name."""
    name = validate_name(name)
    if not is_gcode(name):
        name += DEFAULT_EXTENSION
    target = ensure_inside(root, folder) / name
    with open(target, "x", encoding="ascii"):  # "x": FileExistsError if taken
        pass
    return target


def rename(root, path, new_name):
    """Rename in place; a file renamed without an extension keeps its own."""
    path = ensure_inside(root, path)
    if path == Path(root).resolve():
        raise PermissionError("The top folder can't be renamed.")
    new_name = validate_name(new_name)
    if path.is_file() and not Path(new_name).suffix:
        new_name += path.suffix
    target = path.with_name(new_name)
    if target.exists() and target != path:
        raise FileExistsError(f'"{new_name}" already exists.')
    return path.rename(target)


def delete(root, path):
    path = Path(path)
    if path.is_symlink():  # remove the link itself, never what it points to
        ensure_inside(root, path.parent)
        path.unlink()
        return
    path = ensure_inside(root, path)
    if path == Path(root).resolve():
        raise PermissionError("The top folder can't be deleted.")
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def _tree_size(path):
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink())


def copy_into(src_root, src, dst_root, dst_folder, overwrite=False):
    """Copy file or folder `src` into `dst_folder`; returns the new path.
    FileExistsError when the name is taken and not `overwrite`, OSError
    when the destination lacks space."""
    src = ensure_inside(src_root, src)
    dst_folder = ensure_inside(dst_root, dst_folder)
    target = dst_folder / src.name
    if target == src or src in target.parents:
        raise ValueError("Can't copy an item into itself.")
    if target.exists() and not overwrite:
        raise FileExistsError(f'"{src.name}" already exists in {dst_folder.name or dst_folder}.')

    if shutil.disk_usage(dst_folder).free < _tree_size(src):
        raise OSError(f"Not enough free space to copy {src.name}.")

    if target.exists():
        delete(dst_root, target)
    if src.is_dir():
        shutil.copytree(src, target, symlinks=True)
    else:
        shutil.copy2(src, target)
    _flush()
    return target


def _flush():
    """Push written data to the device, so a USB stick pulled right after
    a copy (without Eject) still has the file."""
    if hasattr(os, "sync"):
        os.sync()


# -- USB drives ---------------------------------------------------------


@dataclass(frozen=True)
class UsbDrive:
    label: str
    mount: Path
    device: str  # /dev/sdX1 on Linux, "E:\" on Windows


def _unescape_mount(field):
    # /proc/mounts escapes space, tab, newline and backslash as \ooo.
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), field)


def _linux_usb_drives():
    drives = []
    try:
        with open("/proc/mounts", encoding="utf-8") as mounts:
            lines = mounts.readlines()
    except OSError:
        return drives
    for line in lines:
        fields = line.split()
        if len(fields) < 2:
            continue
        device, mount = fields[0], _unescape_mount(fields[1])
        if mount.startswith(_LINUX_USB_MOUNT_PREFIXES) and device.startswith("/dev/"):
            drives.append(UsbDrive(Path(mount).name, Path(mount), device))
    return drives


def _windows_usb_drives():
    drive_removable = 2
    kernel32 = ctypes.windll.kernel32
    bitmask = kernel32.GetLogicalDrives()
    drives = []
    for i in range(26):
        if not bitmask & (1 << i):
            continue
        root = f"{chr(ord('A') + i)}:\\"
        if kernel32.GetDriveTypeW(root) != drive_removable:
            continue
        label_buf = ctypes.create_unicode_buffer(261)
        ok = kernel32.GetVolumeInformationW(root, label_buf, 261, None, None, None, None, 0)
        if not ok:  # empty card reader slot
            continue
        label = label_buf.value or "USB Drive"
        drives.append(UsbDrive(f"{label} ({root[:2]})", Path(root), root))
    return drives


def find_usb_drives():
    """Mounted removable drives, in a stable order."""
    if sys.platform.startswith("linux"):
        drives = _linux_usb_drives()
    elif sys.platform == "win32":
        drives = _windows_usb_drives()
    else:
        drives = []
    return sorted(drives, key=lambda d: str(d.mount))


def _run(args):
    try:
        result = subprocess.run(
            args, capture_output=True, text=True, timeout=_EJECT_TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{args[0]} did not answer within {_EJECT_TIMEOUT_S} s.") from exc
    return result.returncode, (result.stderr or result.stdout).strip()


def eject_usb(drive):
    """Unmount (and power off where possible) `drive`. RuntimeError with
    the system's message when it can't - typically a file on it is still
    open."""
    _flush()
    if sys.platform.startswith("linux"):
        if not _DEVICE_PATTERN.match(drive.device):
            raise RuntimeError(f"Unexpected device name: {drive.device}")
        if shutil.which("udisksctl"):
            code, message = _run(["udisksctl", "unmount", "-b", drive.device])
            if code != 0:
                raise RuntimeError(message or "Unmount failed.")
            # Best effort: spins the stick down; it's already safe to pull.
            _run(["udisksctl", "power-off", "-b", drive.device])
            return
        code, message = _run(["umount", str(drive.mount)])
        if code != 0:
            raise RuntimeError(message or "Unmount failed.")
        return
    if sys.platform == "win32":
        if not _WINDOWS_DRIVE_PATTERN.match(drive.device):
            raise RuntimeError(f"Unexpected drive: {drive.device}")
        script = (
            "(New-Object -ComObject Shell.Application).Namespace(17)"
            f".ParseName('{drive.device[:2]}').InvokeVerb('Eject')"
        )
        code, message = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
        if code != 0:
            raise RuntimeError(message or "Eject failed.")
        return
    raise RuntimeError("Eject isn't supported on this system.")

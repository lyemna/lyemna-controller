# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL examples (examples/hal/<name>/) as the HAL section's Examples
dialog lists them, and whether one may be loaded into the running HAL.

Only shown in Developer mode (Settings › Interface). No Qt, so it can be
tested on its own (tests/test_hal_examples.py).

Loading runs `halcmd -i <ini> -f <file>` (bridge.load_hal_file). It is
limited to the example folders on purpose: a file from anywhere else
(USB, a download) never reaches the running HAL this way.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from . import hal_graph

# The examples' folder, next to the controller's code (not the ini's:
# the machine's config folder holds the machine's files, not examples).
ROOT = Path(__file__).resolve().parent.parent / "examples" / "hal"

_NAME = re.compile(r"[a-z0-9][a-z0-9_]{0,47}$")
_MAX_README = 64 * 1024
_MAX_SUMMARY = 600


@dataclass
class Example:
    name: str
    folder: Path
    title: str
    summary: str

    @property
    def hal(self):
        return self.folder / f"{self.name}.hal"

    @property
    def readme(self):
        return self.folder / "README.md"

    @property
    def wiring(self):
        """The wiring drawing, or None for a software-only example."""
        path = self.folder / "wiring.svg"
        return path if path.is_file() else None

    @property
    def graph(self):
        path = self.folder / "graph.svg"
        return path if path.is_file() else None


def _plain(text):
    """Markdown inline marks off, for a plain label."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return text.replace("**", "").replace("`", "")


def read_readme(text):
    """(title, summary): the first '# ' heading and the first paragraph
    after it (not a quote, table or picture), as plain text."""
    title, summary, para = "", "", []
    for line in text.splitlines():
        stripped = line.strip()
        if not title:
            if stripped.startswith("# "):
                title = _plain(stripped[2:].strip())
            continue
        if not stripped:
            if para:
                break
            continue
        if stripped.startswith(("#", ">", "|", "!", "```", "-")):
            if para:
                break
            continue
        para.append(stripped)
    summary = _plain(" ".join(para))
    if len(summary) > _MAX_SUMMARY:
        summary = summary[:_MAX_SUMMARY].rsplit(" ", 1)[0] + "…"
    return title, summary


def list_examples(root=ROOT):
    """Every example folder with its <name>.hal, by name. A folder whose
    name isn't a plain example name, or a link, is left out."""
    root = Path(root)
    found = []
    try:
        folders = sorted(root.iterdir())
    except OSError:
        return []
    for folder in folders:
        name = folder.name
        if not _NAME.match(name) or folder.is_symlink() or not folder.is_dir():
            continue
        hal = folder / f"{name}.hal"
        if not hal.is_file() or hal.is_symlink():
            continue
        title, summary = name, ""
        readme = folder / "README.md"
        try:
            if readme.is_file() and readme.stat().st_size <= _MAX_README:
                title, summary = read_readme(readme.read_text(encoding="utf-8", errors="replace"))
                title = title or name
        except OSError:
            pass
        found.append(Example(name, folder, title, summary))
    return found


def is_example_file(path, root=ROOT):
    """True only for an example's own <name>.hal inside `root` (after
    resolving links): what bridge.load_hal_file accepts."""
    try:
        path = Path(path).resolve(strict=True)
        root = Path(root).resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    return (path.parent.parent == root and path.name == f"{path.parent.name}.hal"
            and _NAME.match(path.parent.name) is not None and path.is_file())


def loaded_at_start(example, ini_path):
    """True when the ini names the example's file (HALFILE or
    POSTGUI_HALFILE): it is in the running HAL already."""
    try:
        files, _ini = hal_graph.machine_files(ini_path)
    except (OSError, ValueError):
        return False
    target = example.hal.resolve()
    return any(f.path and Path(f.path).resolve() == target for f in files)


def loadrt_modules(text):
    """The realtime modules a file's loadrt lines load, in order."""
    out = []
    for line in text.splitlines():
        words = line.split("#", 1)[0].split()
        if len(words) > 1 and words[0] == "loadrt" and words[1] not in out:
            out.append(words[1])
    return out


def load_problem(example, ini_path, linuxcnc_running=True, program_idle=True, exists=None):
    """Why the example can't be loaded into the running HAL now, or None.
    `exists(name)`: whether the running HAL has a component of that name
    (hal.component_exists). HAL loads a realtime module once, so an
    example whose module another file already loaded (siggen in two
    examples) is refused here, before halcmd stops half way. The UI asks
    for confirmation on top of this."""
    if not linuxcnc_running:
        return "LinuxCNC isn't running here: there is no HAL to load it into."
    if not program_idle:
        return "A program or MDI command is running. Load it when the machine is idle."
    try:
        text = example.hal.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"Can't read {example.hal.name}: {exc.strerror or exc}"
    if hal_graph.SETUP_START in text.splitlines():
        return ("This is a complete HAL file: it loads kinematics, motion and EtherCAT itself, "
                "in place of the machine's main HAL file. Open it to look at it; it can't be "
                "added to a running HAL.")
    if loaded_at_start(example, ini_path):
        return "The ini already loads it at start: it is in the running HAL."
    try:
        files, _ini = hal_graph.machine_files(ini_path)
    except (OSError, ValueError):
        files = []
    labels = " ".join(f.label for f in files)
    if "esp1-" in text and "esp32_io.hal" not in labels:
        return ("It joins the ESP32 board's signals, and the ini doesn't load esp32_io.hal. "
                "Add POSTGUI_HALFILE = esp32_io.hal to the ini first.")
    if "pendant-" in text and "pendant.hal" not in labels:
        return "It joins pendant.hal's signals, and the ini doesn't load pendant.hal."
    if exists is not None:
        taken = [m for m in loadrt_modules(text) if exists(m)]
        if taken:
            return (f"The running HAL already has {', '.join(taken)} (another file or example loaded "
                    "it), and HAL loads a module once. Stop LinuxCNC and add the example to the ini "
                    "instead, or restart and load it first.")
    return None

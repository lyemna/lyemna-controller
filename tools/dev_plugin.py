#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Development: install a plugin straight from its source folder, enable
it, and keep its downloaded data (the CAD kernel) out of reach of
reinstalls.

    python3 tools/dev_plugin.py                  # examples/plugins/operator_page
    python3 tools/dev_plugin.py examples/plugins/mist_button

Run it after each change to the plugin, then restart the controller (a
running app keeps the old code). For the controller's developers only:
operators install plugins from a .zip in Settings > Plugins, where they
see and accept the plugin's permissions first. This script installs
without that question, so give it only your own plugins' folders.

The CAD design (builtin_plugins/cad_kernel) is part of the app: it needs
none of this, only a restart.

What it does:
1. Zips the folder in memory (no __pycache__, no hidden files) and
   installs it with the app's own installer (cnc_ui/plugins/installer.py,
   the same checks as Install from .zip; it replaces the old copy).
2. Enables it (Settings > Plugins).
3. Keeps its data folder (plugins/.<id>.data, where Install Kernel puts
   the ~1 GB CAD kernel) in ~/.cache/lyemna-dev/<id>.data, with a link
   to it in plugins/. An update already keeps the data folder; with the
   link, Uninstall keeps it too (it never deletes through a link), so the
   kernel is downloaded once per computer, not once per install. An
   existing data folder is moved there on the first run.
"""

import argparse
import io
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "examples" / "plugins" / "operator_page"
CACHE = Path.home() / ".cache" / "lyemna-dev"


def zip_folder(folder):
    """The plugin folder as zip bytes, its files under <folder name>/."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
            for name in sorted(files):
                if name.startswith(".") or name.endswith(".pyc"):
                    continue
                path = Path(root) / name
                if path.is_symlink():
                    continue  # the installer would refuse it; a plugin ships real files
                z.write(path, Path(folder.name) / path.relative_to(folder))
    return buffer.getvalue()


def keep_data(plugins_dir, plugin_id, cache=CACHE):
    """plugins/.<id>.data as a link to cache/<id>.data (made, or moved there
    once). Returns a line saying what happened."""
    link = plugins_dir / f".{plugin_id}.data"
    target = cache / f"{plugin_id}.data"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    if link.is_symlink():
        if link.resolve() == target.resolve():
            return f"data kept in {target}"
        raise SystemExit(f"{link} links somewhere else ({os.readlink(link)}); move it by hand.")
    if link.exists():
        if target.exists():
            raise SystemExit(f"Both {link} and {target} exist; keep one by hand.")
        shutil.move(str(link), str(target))
        note = f"data moved to {target}"
    else:
        target.mkdir(exist_ok=True, mode=0o700)
        note = f"data will be kept in {target}"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        # Windows without Developer Mode or admin rights can't make the
        # link. Put the data back where the plugin looks for it, so the
        # ~1 GB kernel is never left stranded in the cache (an update keeps
        # the data folder anyway; only Uninstall would lose it).
        if not link.exists() and target.exists() and any(target.iterdir()):
            shutil.move(str(target), str(link))
        return f"data kept in {link} (no link: {exc.strerror or exc})"
    return note


def enable(plugin_id):
    """Add the plugin to Settings > Plugins' enabled list (QSettings)."""
    import json

    from PySide6.QtCore import QSettings

    from cnc_ui.radial_menu_config import APP, ORG

    settings = QSettings(ORG, APP)
    raw = settings.value("plugins/enabled", "[]")
    try:
        ids = json.loads(raw) if isinstance(raw, str) else []
    except ValueError:
        ids = []
    ids = {i for i in ids if isinstance(i, str)} if isinstance(ids, list) else set()
    if plugin_id not in ids:
        settings.setValue("plugins/enabled", json.dumps(sorted(ids | {plugin_id})))
        settings.sync()
        return "enabled"
    return "already enabled"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", nargs="?", default=str(DEFAULT_SOURCE), help="the plugin's source folder")
    parser.add_argument("--no-enable", action="store_true", help="install only")
    parser.add_argument("--no-keep-data", action="store_true",
                        help="leave plugins/.<id>.data as it is (no link to ~/.cache/lyemna-dev)")
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)  # plugins/ is next to the ini
    from cnc_ui.plugins import installer
    from cnc_ui.plugins.manager import default_plugins_dir

    source = Path(args.source).resolve()
    if not (source / "plugin.json").is_file():
        raise SystemExit(f"{source} has no plugin.json")
    plugins_dir = Path(default_plugins_dir())
    try:
        manifest = installer.install_bytes(plugins_dir, zip_folder(source), replace=True)
    except (installer.InstallError, ValueError) as exc:
        raise SystemExit(f"Not installed: {exc}") from None
    print(f"installed {manifest.name} {manifest.version} from {source.relative_to(ROOT) if source.is_relative_to(ROOT) else source}")
    print(f"  permissions: {', '.join(manifest.permissions) or 'none'}")
    if not args.no_enable:
        print(f"  {enable(manifest.id)}")
    if not args.no_keep_data:
        print(f"  {keep_data(plugins_dir, manifest.id)}")
    print("Restart the controller to load it.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Package a plugin folder as the .zip operators install in Settings >
Plugins > Install from .zip...

    python3 tools/make_plugin_zip.py                      # the page example (operator_page)
    python3 tools/make_plugin_zip.py examples/plugins/mist_button
    python3 tools/make_plugin_zip.py --all                # every plugin in examples/plugins
    python3 tools/make_plugin_zip.py --all --out dist

Each zip is <id>-<version>.zip (from its plugin.json), written to the
plugins/ folder next to the ini by default: the Install from .zip...
picker opens there. Git ignores plugins/.

- The files go under <folder name>/, without __pycache__, *.pyc, hidden
  files or links (the installer refuses links).
- The zip is reproducible: sorted entries, a fixed date and fixed
  permissions, so the same sources always give the same bytes and the
  same SHA-256, which a repository index (docs/plugins.md) lists.
- Before it is written, the app's own installer reads it back
  (installer.read_zip: size and file limits, safe paths, plugin.json,
  entry and icon). A plugin it would refuse is never packaged.
- The file is written atomically (a temp file, then a rename).
"""

import argparse
import hashlib
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cnc_ui.plugins import installer  # noqa: E402

EXAMPLES = ROOT / "examples" / "plugins"
DEFAULT_SOURCE = EXAMPLES / "operator_page"
DEFAULT_OUT = ROOT / "plugins"
# The earliest date a zip can hold: no build time in the bytes.
_FIXED_DATE = (1980, 1, 1, 0, 0, 0)
_FILE_MODE = 0o644 << 16


def plugin_files(folder):
    """The files to ship, relative to `folder`, sorted (POSIX paths)."""
    folder = Path(folder)
    found = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__" and not d.startswith(".")]
        for name in files:
            if name.startswith(".") or name.endswith(".pyc"):
                continue
            path = Path(root) / name
            if path.is_symlink():
                continue
            found.append(path.relative_to(folder).as_posix())
    return sorted(found)


def zip_folder(folder):
    """The plugin folder as reproducible zip bytes, under <folder name>/."""
    folder = Path(folder)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative in plugin_files(folder):
            info = zipfile.ZipInfo(f"{folder.name}/{relative}", date_time=_FIXED_DATE)
            info.external_attr = _FILE_MODE
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, (folder / relative).read_bytes())
    return buffer.getvalue()


def package(folder, out_dir):
    """Zip `folder`, check it with the installer, write it to `out_dir`.
    Returns (path, manifest, sha256). Raises installer.InstallError for a
    plugin the app would refuse."""
    folder = Path(folder)
    if not (folder / "plugin.json").is_file():
        raise installer.InstallError(f"{folder}: no plugin.json")
    data = zip_folder(folder)
    manifest, _files = installer.read_zip(data)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{manifest.id}-{manifest.version}.zip"
    fd, tmp = tempfile.mkstemp(dir=out_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path, manifest, hashlib.sha256(data).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Package plugin folders as installable .zip files.")
    parser.add_argument("folders", nargs="*", type=Path,
                        help=f"plugin folders (default: {DEFAULT_SOURCE.relative_to(ROOT)})")
    parser.add_argument("--all", action="store_true", help="every plugin in examples/plugins")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help="where the zips go (default: plugins/ next to the ini)")
    args = parser.parse_args(argv)

    if args.all:
        folders = sorted(p for p in EXAMPLES.iterdir() if (p / "plugin.json").is_file())
    else:
        folders = args.folders or [DEFAULT_SOURCE]
    failed = 0
    for folder in folders:
        try:
            path, manifest, digest = package(folder, args.out)
        except (installer.InstallError, OSError) as exc:
            print(f"{folder}: not packaged: {exc}", file=sys.stderr)
            failed += 1
            continue
        size = path.stat().st_size
        print(f"{manifest.name} {manifest.version}: {path} ({size / 1024:.1f} KB)\n  sha256 {digest}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

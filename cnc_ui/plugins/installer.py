# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Install / uninstall plugins in the plugins folder: from a .zip, or from
a repository (an HTTPS index of zips with SHA-256 hashes).

A zip is checked before anything is written: size and file count
limits, no absolute paths, no "..", no links, a valid plugin.json (at the
top or in one top folder) and its entry file. It is unpacked into a
temporary folder next to the target and renamed into place, so a failed
install never leaves half a plugin behind.
"""

import datetime
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .manifest import MANIFEST_FILE, Manifest, ManifestError, parse_manifest

MAX_ZIP_BYTES = 20 * 1024 * 1024
MAX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_FILES = 500
MAX_INDEX_BYTES = 1024 * 1024
NETWORK_TIMEOUT_S = 15
# file:// is for a repository on a USB stick or a local folder.
_ALLOWED_SCHEMES = ("https", "file")


class InstallError(Exception):
    """An install that was refused or failed; str() is for the operator."""


@dataclass(frozen=True)
class RepositoryEntry:
    id: str
    name: str
    version: str
    description: str
    url: str
    sha256: str


# -- zip ----------------------------------------------------------------------

def _safe_member(info):
    """`info`'s path inside the zip as parts, or InstallError."""
    name = info.filename
    if "\\" in name or name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        raise InstallError(f"Unsafe path in the zip: {name[:80]}")
    parts = PurePosixPath(name).parts
    if any(part in ("..", "") for part in parts):
        raise InstallError(f"Unsafe path in the zip: {name[:80]}")
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise InstallError(f"Links are not allowed in a plugin zip: {name[:80]}")
    return parts


def read_zip(data):
    """(manifest, {relative path: bytes}) from a plugin zip's bytes."""
    if len(data) > MAX_ZIP_BYTES:
        raise InstallError(f"The zip is larger than {MAX_ZIP_BYTES // (1024 * 1024)} MB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise InstallError("This is not a valid .zip file.") from None
    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > MAX_FILES:
            raise InstallError(f"The zip has more than {MAX_FILES} files.")
        if sum(info.file_size for info in infos) > MAX_UNPACKED_BYTES:
            raise InstallError("The zip unpacks to more than 50 MB.")
        paths = {info: _safe_member(info) for info in infos}

        # plugin.json at the top, or in a single top-level folder.
        top = [parts for parts in paths.values() if parts == (MANIFEST_FILE,)]
        prefix = ()
        if not top:
            nested = [parts for parts in paths.values() if len(parts) == 2 and parts[1] == MANIFEST_FILE]
            roots = {parts[0] for parts in paths.values()}
            if len(nested) != 1 or len(roots) != 1:
                raise InstallError(f"No {MANIFEST_FILE} at the top of the zip (or in one folder).")
            prefix = nested[0][:1]

        files = {}
        total = 0
        for info, parts in paths.items():
            if parts[:len(prefix)] != prefix:
                continue
            relative = "/".join(parts[len(prefix):])
            with archive.open(info) as member:
                # Read at most the declared size + 1: a lying header can't flood memory.
                content = member.read(info.file_size + 1)
            if len(content) != info.file_size:
                raise InstallError(f"A file in the zip is damaged: {relative[:80]}")
            total += len(content)
            if total > MAX_UNPACKED_BYTES:
                raise InstallError("The zip unpacks to more than 50 MB.")
            files[relative] = content

    try:
        manifest = parse_manifest(files[MANIFEST_FILE])
    except ManifestError as exc:
        raise InstallError(f"plugin.json: {exc}") from None
    if manifest.entry not in files:
        raise InstallError(f"The entry file {manifest.entry} is missing from the zip.")
    if manifest.icon and manifest.icon not in files:
        raise InstallError(f"The icon {manifest.icon} is missing from the zip.")
    return manifest, files


def peek_zip(path):
    """The manifest of the plugin zip at `path` (for the confirmation)."""
    return read_zip(_read_file(path))[0]


def zip_version(path):
    """The version a plugin zip holds (its plugin.json, read with every
    check of an install), for the Install Plugin list; InstallError when
    it isn't a valid plugin."""
    return peek_zip(path).version


def file_date(path):
    """When the file was made or last changed (its modification time; Linux
    doesn't keep a creation time), as "YYYY-MM-DD HH:MM" local time."""
    return datetime.datetime.fromtimestamp(Path(path).stat().st_mtime).strftime("%Y-%m-%d %H:%M")


def _read_file(path):
    path = Path(path)
    try:
        if path.stat().st_size > MAX_ZIP_BYTES:
            raise InstallError(f"The zip is larger than {MAX_ZIP_BYTES // (1024 * 1024)} MB.")
        return path.read_bytes()
    except OSError as exc:
        raise InstallError(f"Can't read {path.name}: {exc.strerror or exc}") from None


def install_zip(plugins_dir, path, replace=False):
    """Install the plugin zip at `path`; returns its Manifest."""
    return install_bytes(plugins_dir, _read_file(path), replace)


def install_bytes(plugins_dir, data, replace=False):
    manifest, files = read_zip(data)
    plugins_dir = Path(plugins_dir)
    plugins_dir.mkdir(parents=True, exist_ok=True)
    target = plugins_dir / manifest.id
    if target.exists() and not replace:
        raise FileExistsError(manifest.id)

    staging = Path(tempfile.mkdtemp(prefix=f".install-{manifest.id}-", dir=plugins_dir))
    try:
        for relative, content in files.items():
            destination = staging.joinpath(*relative.split("/"))
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
        backup = None
        if target.exists():
            backup = plugins_dir / f".old-{manifest.id}"
            if backup.exists():
                shutil.rmtree(backup)
            os.replace(target, backup)
        os.replace(staging, target)
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
    except OSError as exc:
        raise InstallError(f"Couldn't write the plugin: {exc.strerror or exc}") from None
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    return manifest


def data_folder(plugins_dir, plugin_id):
    """A plugin's own data folder, plugins/.<id>.data: kept when the plugin
    is updated (its folder is replaced), removed when it is uninstalled.
    Hidden, so it is never taken for a plugin. Not created here."""
    return Path(plugins_dir) / f".{plugin_id}.data"


def uninstall(plugins_dir, plugin_id):
    plugins_dir = Path(plugins_dir).resolve()
    target = (plugins_dir / plugin_id).resolve()
    if target.parent != plugins_dir or not target.is_dir():
        raise InstallError(f"{plugin_id} is not installed.")
    try:
        shutil.rmtree(target)
    except OSError as exc:
        raise InstallError(f"Couldn't remove {plugin_id}: {exc.strerror or exc}") from None
    data = data_folder(plugins_dir, plugin_id).resolve()
    if data.parent == plugins_dir and data.is_dir() and not data.is_symlink():
        shutil.rmtree(data, ignore_errors=True)


# -- repository ---------------------------------------------------------------

def check_url(url):
    """`url` when it is https:// (or file://); InstallError otherwise."""
    if not isinstance(url, str) or len(url) > 2000:
        raise InstallError("Enter a repository address.")
    scheme = urllib.parse.urlparse(url.strip()).scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise InstallError("Only https:// (or file://) repositories are allowed.")
    return url.strip()


def _download(url, limit):
    url = check_url(url)
    try:
        with urllib.request.urlopen(url, timeout=NETWORK_TIMEOUT_S) as response:  # noqa: S310 - scheme checked
            final = urllib.parse.urlparse(response.geturl()).scheme.lower()
            if final not in _ALLOWED_SCHEMES:  # redirected to plain http
                raise InstallError("The repository redirected to an insecure address.")
            data = response.read(limit + 1)
    except InstallError:
        raise
    except (OSError, ValueError) as exc:
        raise InstallError(f"Couldn't download {url[:120]}: {exc}") from None
    if len(data) > limit:
        raise InstallError(f"{url[:120]} is too large.")
    return data


def fetch_index(url):
    """The repository's plugins, from its index JSON:
    {"plugins": [{"id", "name", "version", "description", "url", "sha256"}, ...]}.
    A relative "url" is resolved against the index address."""
    try:
        data = json.loads(_download(url, MAX_INDEX_BYTES).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise InstallError("The repository index is not valid JSON.") from None
    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list):
        raise InstallError("The repository index has no “plugins” list.")
    entries = []
    for item in plugins[:500]:
        if not isinstance(item, dict):
            continue
        fields = {key: item.get(key) for key in ("id", "name", "version", "description", "url", "sha256")}
        if not all(isinstance(fields[k], str) for k in ("id", "name", "version", "url", "sha256")):
            continue
        sha = fields["sha256"].lower()
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            continue
        entries.append(RepositoryEntry(
            id=fields["id"][:32], name=fields["name"][:60], version=fields["version"][:16],
            description=(fields["description"] or "")[:500] if isinstance(fields["description"], str) else "",
            url=urllib.parse.urljoin(url, fields["url"]), sha256=sha,
        ))
    return entries


def download_entry(entry):
    """The zip bytes of a repository entry, checked against its SHA-256."""
    data = _download(entry.url, MAX_ZIP_BYTES)
    digest = hashlib.sha256(data).hexdigest()
    if digest != entry.sha256:
        raise InstallError(
            f"{entry.name}: the download doesn't match the repository's SHA-256 - not installed."
        )
    manifest = read_zip(data)[0]
    if manifest.id != entry.id:
        raise InstallError(f"{entry.name}: the zip holds “{manifest.id}”, not “{entry.id}”.")
    return data


def read_installed_manifest(folder):
    """The Manifest of an installed plugin folder; ManifestError if bad."""
    path = Path(folder) / MANIFEST_FILE
    try:
        raw = path.read_bytes()
    except OSError:
        raise ManifestError(f"No {MANIFEST_FILE}.") from None
    manifest = parse_manifest(raw)
    if manifest.id != Path(folder).name:
        raise ManifestError(f"Folder “{Path(folder).name}” holds plugin “{manifest.id}”.")
    if not (Path(folder) / manifest.entry).is_file():
        raise ManifestError(f"The entry file {manifest.entry} is missing.")
    return manifest


__all__ = [
    "InstallError", "Manifest", "RepositoryEntry", "check_url", "download_entry",
    "fetch_index", "install_bytes", "install_zip", "peek_zip", "read_installed_manifest",
    "read_zip", "uninstall",
]

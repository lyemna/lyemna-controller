# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""plugin.json: what a plugin is (id, name, version, ...) and what it may
use (permissions). Parsed strictly - unknown keys and wrong types are
refused - so a bad manifest fails at install time with a clear message,
not later inside the running app. See docs/plugins.md.
"""

import json
import re
from dataclasses import dataclass, field

from ..support import valid_email

MANIFEST_FILE = "plugin.json"
API_VERSION = 1
MAX_MANIFEST_BYTES = 64 * 1024

# What a plugin may ask the app for, through context.machine (cnc_ui/plugins/api.py).
PERMISSIONS = {
    "status": "Read the machine state (machine on, E-stop, position)",
    "coolant": "Switch mist and flood coolant",
    "mdi": "Send MDI commands (G-code) to the machine",
    "estop": "Trip the E-stop (stop the machine; it can't release it)",
    "design": "Read the part designer's design and write STEP files to step_files",
    "cam": "Read the STEP files opened in ncCam (with the plugin's own CAD kernel)",
}


_ID = re.compile(r"^[a-z][a-z0-9_]{2,31}$")
_VERSION = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")
_SETTING_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_ENTRY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}\.py$")
# A picture in the plugin folder (sub-folders allowed, e.g. icons/tab.svg).
_ICON = re.compile(r"^(?:[A-Za-z0-9_-]{1,64}/){0,3}[A-Za-z0-9_.-]{1,64}\.(?:svg|png)$")
_SETTING_TYPES = (bool, int, float, str)
_KEYS = {
    "id", "name", "version", "description", "author", "api_version", "entry",
    "permissions", "settings", "homepage", "icon", "license", "page_layout", "contact",
}
# A sidebar page's room: "normal" in the pages column beside the 3D view
# and Spindle / Feed / Main; "full" in all the room right of the sidebar.
PAGE_LAYOUTS = ("normal", "full")
_REQUIRED = {"id", "name", "version", "api_version"}


class ManifestError(ValueError):
    """A plugin.json that can't be used; str() is for the operator."""


@dataclass(frozen=True)
class Manifest:
    id: str
    name: str
    version: str
    api_version: int
    description: str = ""
    author: str = ""
    homepage: str = ""
    # The plugin's own license (an SPDX id or a name, e.g. "MIT" or
    # "My Plugin License"): the app is GPL with a plugin exception
    # (PLUGIN-EXCEPTION.md), so a plugin may be sold under its own terms.
    license: str = ""
    entry: str = "plugin.py"
    icon: str = ""          # e.g. "icon.svg": the Plugins tab's icon
    permissions: tuple = ()
    # The plugin's own options and their defaults (context.settings).
    settings: dict = field(default_factory=dict)
    page_layout: str = "normal"     # PAGE_LAYOUTS: a sidebar page's room
    # The author's e-mail for bug reports about this plugin (support.py);
    # "" sends them to the controller's contact.
    contact: str = ""

    @property
    def version_tuple(self):
        return tuple(int(part) for part in self.version.split("."))


def _text(data, key, limit, required=False):
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ManifestError(f"“{key}” must be text.")
    value = value.strip()
    if required and not value:
        raise ManifestError(f"“{key}” is empty.")
    if len(value) > limit or any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise ManifestError(f"“{key}” is too long or has control characters.")
    return value


def parse_manifest(raw):
    """A Manifest from plugin.json's bytes or text; ManifestError if invalid."""
    if isinstance(raw, bytes):
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ManifestError("plugin.json is too large.")
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ManifestError("plugin.json is not UTF-8 text.") from None
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ManifestError(f"plugin.json is not valid JSON ({exc.msg}, line {exc.lineno}).") from None
    if not isinstance(data, dict):
        raise ManifestError("plugin.json must be a JSON object.")
    unknown = set(data) - _KEYS
    if unknown:
        raise ManifestError(f"Unknown key(s) in plugin.json: {', '.join(sorted(unknown))}.")
    missing = _REQUIRED - set(data)
    if missing:
        raise ManifestError(f"Missing key(s) in plugin.json: {', '.join(sorted(missing))}.")

    plugin_id = data["id"]
    if not isinstance(plugin_id, str) or not _ID.match(plugin_id):
        raise ManifestError("“id” must be 3-32 lowercase letters, digits or _, starting with a letter.")
    version = data["version"]
    if not isinstance(version, str) or not _VERSION.match(version):
        raise ManifestError("“version” must look like 1.0.0.")
    api_version = data["api_version"]
    if isinstance(api_version, bool) or not isinstance(api_version, int):
        raise ManifestError("“api_version” must be a whole number.")
    if api_version != API_VERSION:
        raise ManifestError(
            f"Made for plugin API {api_version}; this app supports API {API_VERSION}."
        )
    entry = data.get("entry", "plugin.py")
    if not isinstance(entry, str) or not _ENTRY.match(entry):
        raise ManifestError("“entry” must be a Python file name in the plugin folder, e.g. plugin.py.")

    icon = data.get("icon", "")
    if not isinstance(icon, str) or (icon and (not _ICON.match(icon) or ".." in icon)):
        raise ManifestError("“icon” must be an .svg or .png file in the plugin folder, e.g. icon.svg.")

    permissions = data.get("permissions", [])
    if not isinstance(permissions, list) or not all(isinstance(p, str) for p in permissions):
        raise ManifestError("“permissions” must be a list of names.")
    bad = sorted(set(permissions) - set(PERMISSIONS))
    if bad:
        raise ManifestError(
            f"Unknown permission(s): {', '.join(bad)} (known: {', '.join(PERMISSIONS)})."
        )

    settings = data.get("settings", {})
    if not isinstance(settings, dict) or len(settings) > 50:
        raise ManifestError("“settings” must be an object of at most 50 options.")
    for key, value in settings.items():
        if not isinstance(key, str) or not _SETTING_NAME.match(key):
            raise ManifestError(f"Setting name “{key[:40]}” must be lowercase letters, digits or _.")
        if not isinstance(value, _SETTING_TYPES) or (isinstance(value, str) and len(value) > 500):
            raise ManifestError(f"Setting “{key}” must be true/false, a number or short text.")

    contact = data.get("contact", "")
    if not isinstance(contact, str) or (contact.strip() and not valid_email(contact)):
        raise ManifestError("“contact” must be an e-mail address, like support@example.com.")

    page_layout = data.get("page_layout", "normal")
    if page_layout not in PAGE_LAYOUTS:
        raise ManifestError(f"“page_layout” must be one of {', '.join(PAGE_LAYOUTS)}.")

    return Manifest(
        id=plugin_id,
        name=_text(data, "name", 60, required=True),
        version=version,
        api_version=api_version,
        description=_text(data, "description", 500),
        author=_text(data, "author", 100),
        homepage=_text(data, "homepage", 300),
        license=_text(data, "license", 80),
        entry=entry,
        icon=icon,
        permissions=tuple(dict.fromkeys(permissions)),
        settings=dict(settings),
        page_layout=page_layout,
        contact=contact.strip(),
    )

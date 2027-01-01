# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Plugins: Python add-ons installed from a .zip or a repository, each a
folder with a plugin.json manifest and an entry file. See docs/plugins.md."""

from .api import DesignApi, MachineApi, Plugin, PluginContext, PluginPermissionError
from .installer import InstallError
from .manager import BUILTIN_DIR, PluginManager, default_plugins_dir
from .ui_api import UiApi
from .manifest import API_VERSION, PERMISSIONS, Manifest, ManifestError, parse_manifest

__all__ = [
    "API_VERSION", "DesignApi", "InstallError", "MachineApi", "Manifest", "ManifestError", "PERMISSIONS",
    "BUILTIN_DIR", "Plugin", "PluginContext", "PluginManager", "PluginPermissionError", "UiApi", "default_plugins_dir",
    "parse_manifest",
]

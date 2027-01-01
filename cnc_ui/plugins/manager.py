# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""PluginManager: the installed plugins, which are enabled, and running
them. Enabled plugins are loaded at start-up and when enabled in
Settings > Plugins; their pages become tabs on the Plugins page.

A plugin's code runs in the app, so every call into it (load,
create_plugin, create_page, deactivate) is wrapped: an exception is
shown in the Problems tab and that plugin is switched off, the app keeps
running.
"""

import importlib.util
import json
import sys
import types
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QIcon

from ..radial_menu_config import APP, ORG
from . import installer
from .api import DesignApi, MachineApi, PluginContext
from .ui_api import UiApi
from .manifest import ManifestError

# Lyemna's own features written as plugins (the CAD design): part of the
# app, always on, never installed or removed.
BUILTIN_DIR = Path(__file__).resolve().parents[2] / "builtin_plugins"
_PACKAGE = "lyemna_plugins"  # plugins import as lyemna_plugins.<id>


def default_plugins_dir():
    """plugins/ next to the ini (like nc_files)."""
    return Path.cwd() / "plugins"


@dataclass
class InstalledPlugin:
    id: str
    folder: Path
    manifest: object = None   # Manifest, or None when broken
    error: str = ""           # why it can't be used
    builtin: bool = False     # part of the app (BUILTIN_DIR)


class _SettingsState:
    """Which plugins are enabled - QSettings "plugins/enabled"."""

    def load(self):
        raw = QSettings(ORG, APP).value("plugins/enabled", "[]")
        try:
            ids = json.loads(raw) if isinstance(raw, str) else []
        except ValueError:
            ids = []
        return {i for i in ids if isinstance(i, str)} if isinstance(ids, list) else set()

    def save(self, ids):
        QSettings(ORG, APP).setValue("plugins/enabled", json.dumps(sorted(ids)))


class _Running:
    def __init__(self, manifest, module, plugin, machine, design, ui=None):
        self.manifest = manifest
        self.module = module
        self.plugin = plugin
        self.machine = machine
        self.design = design
        self.ui = ui


class PluginManager(QObject):
    # A plugin started (id) / stopped (id): the Plugins page adds/removes its tab.
    activated = Signal(str)
    deactivated = Signal(str)
    # The installed list or an enabled flag changed.
    changed = Signal()
    problem = Signal(str)

    def __init__(self, bridge=None, plugins_dir=None, state=None, parent=None, design_feed=None, builtin_dir=None):
        super().__init__(parent)
        self.bridge = bridge
        self.design_feed = design_feed      # DesignFeed, for the "design" permission
        self.plugins_dir = Path(plugins_dir or default_plugins_dir())
        self.builtin_dir = Path(builtin_dir) if builtin_dir else None
        self._state = state or _SettingsState()
        self._enabled = self._state.load()
        self._running = {}

    # -- discovery --------------------------------------------------------

    def installed(self):
        """Every plugin folder, sorted by name; broken ones carry .error.
        A built-in one hides an installed copy with its id (from before
        it was built in)."""
        plugins = []
        builtin = self._folders(self.builtin_dir)
        names = {folder.name for folder in builtin}
        for folder in builtin + [f for f in self._folders(self.plugins_dir) if f.name not in names]:
            entry = InstalledPlugin(folder.name, folder, builtin=folder in builtin)
            try:
                entry.manifest = installer.read_installed_manifest(folder)
            except ManifestError as exc:
                entry.error = str(exc)
            plugins.append(entry)
        return sorted(plugins, key=lambda p: (p.manifest.name.lower() if p.manifest else p.id))

    @staticmethod
    def _folders(parent):
        if parent is None or not parent.is_dir():
            return []
        return [f for f in sorted(parent.iterdir()) if f.is_dir() and not f.name.startswith((".", "__"))]

    def is_builtin(self, plugin_id):
        return any(folder.name == plugin_id for folder in self._folders(self.builtin_dir))

    def _data_folder(self, plugin):
        # A built-in's data stays beside the app, in plugins/, where an
        # installed copy had it: the CAD kernel isn't downloaded again.
        parent = self.builtin_dir.parent / "plugins" if plugin.builtin else self.plugins_dir
        return installer.data_folder(parent, plugin.id)

    def get(self, plugin_id):
        return next((p for p in self.installed() if p.id == plugin_id), None)

    def is_enabled(self, plugin_id):
        return plugin_id in self._enabled or self.is_builtin(plugin_id)

    def is_running(self, plugin_id):
        return plugin_id in self._running

    def running(self):
        """[(manifest, plugin object)] of the running plugins."""
        return [(r.manifest, r.plugin) for r in self._running.values()]

    # -- lifecycle --------------------------------------------------------

    def start(self):
        """Start the built-in and the enabled plugins (at app start-up)."""
        for plugin in self.installed():
            if plugin.builtin or plugin.id in self._enabled:
                self._activate(plugin)

    def shutdown(self):
        for plugin_id in list(self._running):
            self._deactivate(plugin_id)

    def set_enabled(self, plugin_id, enabled):
        """Enable (and start) or disable (and stop) a plugin; False when
        it failed to start (the reason went to `problem`)."""
        plugin = self.get(plugin_id)
        if plugin is None or (plugin.builtin and not enabled):
            return False
        ok = True
        if enabled:
            ok = self._activate(plugin)
            if ok:
                self._enabled.add(plugin_id)
        else:
            self._deactivate(plugin_id)
            self._enabled.discard(plugin_id)
        self._state.save(self._enabled)
        self.changed.emit()
        return ok

    def _activate(self, plugin):
        if plugin.id in self._running:
            return True
        if plugin.manifest is None:
            self._report(plugin.id, f"can't start: {plugin.error}")
            return False
        manifest = plugin.manifest
        machine = MachineApi(self.bridge, manifest.permissions)
        design = DesignApi(self.design_feed, manifest.permissions)
        ui = UiApi(self.bridge, manifest.permissions)
        context = PluginContext(
            manifest, plugin.folder, machine, dict(manifest.settings), self.problem.emit, design,
            self._data_folder(plugin), ui,
        )
        try:
            module = self._load_module(manifest, plugin.folder)
            create = getattr(module, "create_plugin", None)
            if not callable(create):
                raise AttributeError(f"{manifest.entry} has no create_plugin(context) function.")
            instance = create(context)
            if instance is None:
                raise TypeError("create_plugin(context) returned None.")
        except Exception as exc:  # noqa: BLE001 - plugin code: anything can be raised
            machine.close()
            design.close()
            ui.close()
            self._unload_module(manifest.id)
            self._report(manifest.name, f"failed to start: {type(exc).__name__}: {exc}")
            return False
        self._running[manifest.id] = _Running(manifest, module, instance, machine, design, ui)
        self.activated.emit(manifest.id)
        return True

    def _deactivate(self, plugin_id):
        running = self._running.pop(plugin_id, None)
        if running is None:
            return
        self.deactivated.emit(plugin_id)  # the page goes first
        deactivate = getattr(running.plugin, "deactivate", None)
        if callable(deactivate):
            try:
                deactivate()
            except Exception as exc:  # noqa: BLE001
                self._report(running.manifest.name, f"error while stopping: {exc}")
        from .. import diagnosis  # noqa: PLC0415

        diagnosis.remove_plugin(plugin_id)
        running.machine.close()
        running.design.close()
        if running.ui is not None:
            running.ui.close()
        self._unload_module(plugin_id)

    def icon(self, plugin_id):
        """The plugin's tab icon (plugin.json "icon"), or an empty QIcon."""
        plugin = self.get(plugin_id)
        manifest = plugin.manifest if plugin else None
        if not manifest or not manifest.icon:
            return QIcon()
        path = (plugin.folder / manifest.icon).resolve()
        if plugin.folder.resolve() not in path.parents or not path.is_file():
            return QIcon()
        return QIcon(str(path))

    def create_page(self, plugin_id, parent):
        """The running plugin's tab widget, or None (no page, or it failed)."""
        return self._create_widget(plugin_id, "create_page", parent, "page")

    def create_sidebar_page(self, plugin_id, parent):
        """The running plugin's page for a sidebar section of its own, or
        None (it has none, or it failed: the reason went to `problem`)."""
        return self._create_widget(plugin_id, "create_sidebar_page", parent, "sidebar page")

    def manifest(self, plugin_id):
        """The running plugin's manifest, or None."""
        running = self._running.get(plugin_id)
        return running.manifest if running is not None else None

    def design_ready(self, plugin_id):
        """False while the running plugin says that its 3D can't work yet
        (an optional design_ready(): the CAD engine isn't installed). The
        Design section then keeps its 2D designer."""
        running = self._running.get(plugin_id)
        ready = getattr(running.plugin, "design_ready", None) if running else None
        if not callable(ready):
            return True
        try:
            return bool(ready())
        except Exception as exc:  # noqa: BLE001
            self._report(running.manifest.name, f"design_ready failed: {type(exc).__name__}: {exc}")
            return False

    def create_design_view(self, plugin_id, parent):
        """The running plugin's view for the Design section's left column,
        or None. Only for plugins with the "design" permission."""
        return self._create_widget(plugin_id, "create_design_view", parent, "design view", "design")

    def create_design_tools(self, plugin_id, parent):
        """The running plugin's widget for the Design view's corner, or None.
        Only for plugins with the "design" permission."""
        return self._create_widget(plugin_id, "create_design_tools", parent, "design tools", "design")

    def create_design_panel(self, plugin_id, parent):
        """The running plugin's right-column panel for its 3D view, or None.
        Only for plugins with the "design" permission."""
        return self._create_widget(plugin_id, "create_design_panel", parent, "design panel", "design")

    def cam_step_reader(self):
        """For ncCam: a function path -> (plugin name, reply) from the first
        running plugin with the "cam" permission that reads STEP files, or
        None. The reply is unchecked (kernel_mesh.mesh_from_reply checks
        it); the call runs on ncCam's worker thread."""
        for running in self._running.values():
            if "cam" not in running.manifest.permissions:
                continue
            read = getattr(running.plugin, "read_cam_step", None)
            if not callable(read):
                continue
            name = running.manifest.name

            def reader(path, read=read, name=name):
                return name, read(str(path))

            return reader
        return None

    def _create_widget(self, plugin_id, method, parent, what, permission=None):
        running = self._running.get(plugin_id)
        if running is None or (permission and permission not in running.manifest.permissions):
            return None
        create = getattr(running.plugin, method, None)
        if not callable(create):
            return None
        try:
            return create(parent)
        except Exception as exc:  # noqa: BLE001
            self._report(running.manifest.name, f"{what} failed: {type(exc).__name__}: {exc}")
            return None

    def _report(self, name, text):
        self.problem.emit(f"Plugin {name} {text}")

    # -- modules ----------------------------------------------------------

    @staticmethod
    def _load_module(manifest, folder):
        # The plugin folder is a package (lyemna_plugins.<id>) whose
        # __init__ is the entry file, so `from . import helpers` works
        # inside a plugin.
        if _PACKAGE not in sys.modules:
            package = types.ModuleType(_PACKAGE)
            package.__path__ = []
            sys.modules[_PACKAGE] = package
        name = f"{_PACKAGE}.{manifest.id}"
        spec = importlib.util.spec_from_file_location(
            name, Path(folder) / manifest.entry, submodule_search_locations=[str(folder)]
        )
        if spec is None or spec.loader is None:
            raise ImportError(f"can't load {manifest.entry}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def _unload_module(plugin_id):
        prefix = f"{_PACKAGE}.{plugin_id}"
        for name in [n for n in sys.modules if n == prefix or n.startswith(prefix + ".")]:
            del sys.modules[name]

    # -- install / uninstall ---------------------------------------------

    def install_zip(self, path, replace=False):
        self.refuse_builtin(installer.peek_zip(path))
        return self._install(lambda: installer.install_zip(self.plugins_dir, path, replace))

    def install_bytes(self, data, replace=False):
        self.refuse_builtin(installer.read_zip(data)[0])
        return self._install(lambda: installer.install_bytes(self.plugins_dir, data, replace))

    def refuse_builtin(self, manifest):
        """InstallError for a plugin that is part of the app."""
        if self.is_builtin(manifest.id):
            raise installer.InstallError(f"{manifest.name} is built into the controller: nothing to install.")

    def _install(self, action):
        # FileExistsError (already installed, not `replace`) and
        # InstallError go to the caller.
        try:
            manifest = action()
        finally:
            self.changed.emit()
        # An update of a running plugin: restart it on the new code.
        if manifest.id in self._running:
            self._deactivate(manifest.id)
            self._activate(self.get(manifest.id))
        return manifest

    def uninstall(self, plugin_id):
        if self.is_builtin(plugin_id):
            raise installer.InstallError("This is part of the controller and can't be uninstalled.")
        self._deactivate(plugin_id)
        installer.uninstall(self.plugins_dir, plugin_id)
        self._enabled.discard(plugin_id)
        self._state.save(self._enabled)
        self.changed.emit()

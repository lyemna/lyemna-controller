# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""What a plugin's code gets: a PluginContext with its manifest, folder,
settings, a log, and `machine` - the only way it is meant to reach
LinuxCNC. Each machine call checks the permission it needs from
plugin.json, so a plugin can only do what the operator agreed to when
enabling it.

This is a guard, not a sandbox: plugin code is ordinary Python running
inside the app. Install only plugins you trust (docs/plugins.md).
"""

import logging
import warnings
from pathlib import Path

from PySide6.QtCore import QObject, Signal

MAX_MDI_LENGTH = 255


class PluginPermissionError(PermissionError):
    pass


class Plugin:
    """Base class for a plugin (optional - any object with these methods
    works). The entry file's create_plugin(context) returns one."""

    def __init__(self, context):
        self.context = context

    def create_page(self, parent):
        """The widget for this plugin's tab on the Plugins page, or None
        for a plugin without a page."""
        return None

    def create_sidebar_page(self, parent):
        """A page of its own in the right column, with a button in the
        sidebar (the plugin's name and icon), or None. The operator can
        move or hide that button in Settings › Sidebar. Build it from
        context.ui to look like the app's pages. It may have
        shutdown() (before it is deleted: plugin off, theme change, app
        exit) and set_active(bool) (its section opened / left)."""
        return None

    def create_design_view(self, parent):
        """A view for the Design section's left column (where the 2D
        drawing is), shown by the Design page's 2D | 3D switch, or None.
        Needs the "design" permission. It may have set_active(bool)
        (shown / hidden) and shutdown() (before it is deleted)."""
        return None

    def create_design_tools(self, parent):
        """A widget for the Design view's top-right corner, next to 2D | 3D
        (buttons such as Export STEP...), or None. Needs the "design"
        permission."""
        return None

    def create_design_panel(self, parent):
        """A panel for the right column, shown instead of the designer's
        values while this plugin's 3D view is shown (a toolbar of 3D
        tools), or None. Needs the "design" permission."""
        return None

    def read_cam_step(self, path):
        """ncCam: the part in the STEP file at `path`, read by the plugin's
        own CAD kernel, as the kernel worker's "read_step" reply (a dict;
        cnc_ui/nccam/kernel_mesh.py checks it), or None when the plugin
        can't read it now (kernel not installed). Raise to report a
        failure: ncCam then reads the file itself. Needs the "cam"
        permission. Called on ncCam's worker thread, not the UI's: it may
        block (a large part takes seconds) but must be thread-safe."""
        return None

    def deactivate(self):
        """Called when the plugin is disabled, uninstalled or the app
        closes: stop timers, release resources."""


class MachineApi(QObject):
    """LinuxCNC for a plugin. Signals mirror the bridge; their
    connections are dropped when the plugin is deactivated."""

    coolantChanged = Signal(bool, bool)  # mist, flood
    machineOnChanged = Signal(bool)
    estopChanged = Signal(bool)
    positionChanged = Signal(float, float, float)  # work X Y Z

    def __init__(self, bridge, permissions, parent=None):
        super().__init__(parent)
        self._bridge = bridge
        self._permissions = frozenset(permissions)
        self.mist = False
        self.flood = False
        self.machine_on = False
        self.estopped = False
        self._connections = []
        if bridge is None:
            return
        if self._permissions & {"coolant", "status"}:
            self._listen(bridge.coolantChanged, self._on_coolant)
        if "status" in self._permissions:
            self._listen(bridge.machineOnChanged, self._on_machine_on)
            self._listen(bridge.estopChanged, self._on_estop)
            self._listen(bridge.positionChanged, self.positionChanged.emit)

    def _listen(self, signal, slot):
        signal.connect(slot)
        self._connections.append((signal, slot))

    def close(self):
        for signal, slot in self._connections:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._connections = []
        self._bridge = None
        # And whatever the plugin connected to these signals (PySide warns
        # about a signal nobody was connected to - harmless here).
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            for signal in (self.coolantChanged, self.machineOnChanged,
                           self.estopChanged, self.positionChanged):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass

    def _require(self, permission):
        if permission not in self._permissions:
            raise PluginPermissionError(
                f"This plugin needs the “{permission}” permission in its plugin.json."
            )
        if self._bridge is None:
            raise RuntimeError("The plugin is no longer active.")

    # -- state ------------------------------------------------------------

    def _on_coolant(self, mist, flood):
        if (mist, flood) != (self.mist, self.flood):
            self.mist, self.flood = bool(mist), bool(flood)
            self.coolantChanged.emit(self.mist, self.flood)

    def _on_machine_on(self, on):
        if on != self.machine_on:
            self.machine_on = bool(on)
            self.machineOnChanged.emit(self.machine_on)

    def _on_estop(self, tripped):
        if tripped != self.estopped:
            self.estopped = bool(tripped)
            self.estopChanged.emit(self.estopped)

    # -- commands ---------------------------------------------------------

    def set_mist(self, on):
        self._require("coolant")
        self._bridge.set_mist(bool(on))

    def set_flood(self, on):
        self._require("coolant")
        self._bridge.set_flood(bool(on))

    def estop(self):
        """Trip the E-stop, like the on-screen E-Stop button (a pendant's
        stop key). There is deliberately no way to release it from a
        plugin: re-arming stays with the operator, on the screen."""
        self._require("estop")
        self._bridge.estop()

    def mdi(self, line):
        """Send one MDI line (e.g. "G0 Z10")."""
        self._require("mdi")
        if not isinstance(line, str) or not line.strip():
            raise ValueError("An MDI command is one line of text.")
        if len(line) > MAX_MDI_LENGTH or any(c in line for c in "\r\n\x00"):
            raise ValueError(f"An MDI command is one line of at most {MAX_MDI_LENGTH} characters.")
        self._bridge.mdi(line.strip())


class DesignApi(QObject):
    """The part designer for a plugin (the `design` permission): the
    current design (design.to_dict, a copy - changing it changes nothing
    in the app), a signal when it changes, and where a STEP file may go."""

    designChanged = Signal(object)
    # The Design page's Undo / Redo state changed: (can undo, can redo).
    historyChanged = Signal(bool, bool)

    def __init__(self, feed, permissions, step_root=None, parent=None):
        super().__init__(parent)
        self._feed = feed
        self._allowed = "design" in frozenset(permissions)
        self._step_root = step_root
        if feed is not None and self._allowed:
            feed.changed.connect(self.designChanged.emit)
            feed.historyChanged.connect(self.historyChanged.emit)

    def close(self):
        if self._feed is not None and self._allowed:
            try:
                self._feed.changed.disconnect(self.designChanged.emit)
            except (RuntimeError, TypeError):
                pass
            try:
                self._feed.historyChanged.disconnect(self.historyChanged.emit)
            except (RuntimeError, TypeError):
                pass
        self._feed = None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                self.designChanged.disconnect()
            except (RuntimeError, TypeError):
                pass
            try:
                self.historyChanged.disconnect()
            except (RuntimeError, TypeError):
                pass

    def _require(self):
        if not self._allowed:
            raise PluginPermissionError("This plugin needs the “design” permission in its plugin.json.")
        if self._feed is None:
            raise RuntimeError("The plugin is no longer active.")

    def current(self):
        """The designer's design as design.to_dict, or None before the
        Design page has one."""
        self._require()
        return self._feed.latest()

    def set_model3d(self, model3d):
        """Replace the design's 3D features (a list of JSON objects, each with
        a "type"): the Design page applies it as an edit (Undo undoes it)
        and saves it with the design. Raises ValueError when it isn't plain
        JSON within the limits (design.check_model3d)."""
        from ..nccam import design as design_model  # noqa: PLC0415

        self._require()
        try:
            checked = design_model.check_model3d(model3d)
        except design_model.DesignError as exc:
            raise ValueError(str(exc)) from None
        self._feed.request_model3d(checked)

    def set_base3d(self, base):
        """What the 3D part starts from: "empty" (origin planes only) or
        "design" (the 2D part). One edit on the Design page (Undo)."""
        from ..nccam import design as design_model  # noqa: PLC0415

        self._require()
        if base not in design_model.BASES_3D:
            raise ValueError(f"The 3D start is one of {', '.join(design_model.BASES_3D)}.")
        self._feed.request_base3d(base)

    def undo(self):
        """Undo the Design page's last edit (as its Undo button)."""
        self._require()
        self._feed.request_history("undo")

    def redo(self):
        """Redo the edit Undo took back (as the Design page's Redo button)."""
        self._require()
        self._feed.request_history("redo")

    def history(self):
        """(can undo, can redo) on the Design page."""
        self._require()
        return self._feed.history()

    def show_3d(self, show):
        """Switch the Design section to 3D (this plugin's view and panel) or
        back to 2D (the drawing and the designer's values)."""
        self._require()
        self._feed.request_view(bool(show))

    def step_path(self, name):
        """The path for a STEP file called `name` in step_files (next to
        the ini), the folder made if needed. The name is checked like any
        file name typed on the controller (no folders, no ..); .step is
        added. Raises ValueError for a bad name."""
        from .. import file_manager  # noqa: PLC0415

        self._require()
        if not isinstance(name, str):
            raise ValueError("A file name is text.")
        name = file_manager.validate_name(name)  # ValueError with the reason
        if not name.lower().endswith((".step", ".stp")):
            name += ".step"
        root = Path(self._step_root or file_manager.default_step_root())
        root.mkdir(parents=True, exist_ok=True)
        try:
            return file_manager.ensure_inside(root, root / name)
        except PermissionError as exc:
            raise ValueError(str(exc)) from None


class PluginContext:
    """Everything the app hands a plugin."""

    def __init__(self, manifest, folder, machine, settings, problem, design=None, data_folder=None, ui=None):
        self.manifest = manifest
        self.id = manifest.id
        self.folder = folder        # the plugin's own folder (read its files from here)
        # Where to keep large or downloaded data (plugins/.<id>.data, made
        # on first use): kept across updates, removed on uninstall.
        self.data_folder = data_folder
        self.machine = machine      # MachineApi
        self.design = design        # DesignApi (usable with the "design" permission)
        self.ui = ui                # UiApi: the app's widgets for the plugin's pages
        self.settings = settings    # plugin.json "settings" defaults (a copy)
        self._problem = problem
        self.logger = logging.getLogger(f"lyemna.plugins.{manifest.id}")

    def log(self, text):
        self.logger.info("%s", text)

    def report_problem(self, text, why="", fix=()):
        """Show `text` in the Problems tab, labelled with the plugin's name,
        and log it. With `why` and `fix` (a list of short steps) it is a
        known problem too: the problem dialog and Settings › Logs explain
        it with them, and its bug report goes to the plugin's author
        (plugin.json "contact")."""
        from .. import diagnosis  # noqa: PLC0415

        text = str(text)[:500]
        if why or fix:
            diagnosis.report(f"{self.manifest.name}: {text}"[:200], text, str(why)[:500],
                             [str(step)[:500] for step in list(fix)[:diagnosis.MAX_FIX_STEPS]],
                             plugin=self.id)
        # (Logged by the Problems tab, as every problem.)
        self._problem(f"{self.manifest.name}: {text}")

    def add_problem_rule(self, pattern, title, what, why, fix=()):
        """Teach the controller one of this plugin's known problems: when a
        log line matches `pattern` (a regular expression; its named groups
        fill {name} in the texts), the problem dialog and Settings › Logs
        explain it with `title`, `what`, `why` and the `fix` steps, and the
        bug report goes to the plugin's author. ValueError when a text is
        too long or the pattern is not valid. Removed when the plugin stops."""
        from .. import diagnosis  # noqa: PLC0415

        diagnosis.add_rule(diagnosis.Rule(f"plugin:{self.id}:{str(title)[:60]}", pattern, title, what, why,
                                          tuple(fix), "A plugin doesn't start", "error", self.id))

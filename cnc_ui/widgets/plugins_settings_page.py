# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings dialog > Plugins: install a plugin from a .zip or a
repository, enable / disable and uninstall installed ones. These apply
right away (not on the dialog's Save) - like installing an app.

Enabling asks first, listing the plugin's permissions: a plugin is
Python code running inside this app.
"""

import threading

from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..plugins import PERMISSIONS, InstallError, installer
from ..radial_menu_config import APP, ORG
from ..theme import (
    BORDER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    START_LINE_ORANGE,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
)
from .file_browser_dialog import FileBrowserDialog
from .message_dialog import ask_confirm, ask_text, show_error

_REPOSITORY_KEY = "plugins/repository"
_TRUST_TEXT = (
    "Plugins are Python code that runs inside this app with its access to the "
    "machine and files. Install only plugins from people you trust."
)


def _button(text, slot, style=BUTTON_STYLE):
    btn = QPushButton(text)
    btn.setStyleSheet(
        style + WIDE_BUTTON_PADDING + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
    )
    btn.setMinimumHeight(36)
    btn.clicked.connect(slot)
    return btn


def _label(text, style):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(style + " background: transparent;")
    return label


def _permissions_text(permissions):
    if not permissions:
        return "No machine access."
    return "\n".join(f"• {PERMISSIONS.get(p, p)}" for p in permissions)


class _Worker(QObject):
    """Runs a network call off the UI thread; `done` arrives on the UI thread."""

    done = Signal(object, object)  # result, error text

    def run(self, action):
        def target():
            try:
                self.done.emit(action(), None)
            except InstallError as exc:
                self.done.emit(None, str(exc))
            except Exception as exc:  # noqa: BLE001 - never leave the page "busy"
                self.done.emit(None, f"Unexpected error: {type(exc).__name__}: {exc}")

        threading.Thread(target=target, daemon=True).start()


class PluginsSettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._manager = None
        self._repository = []
        self._busy = False
        self._worker = _Worker(self)
        self._worker.done.connect(self._on_worker_done)
        self._pending = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("Plugins")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)
        root.addWidget(_label(_TRUST_TEXT, f"color: {START_LINE_ORANGE}; font-weight: 600;"))
        root.addWidget(_label(
            "Changes here apply right away. Enabled plugins with a page appear as tabs "
            "on the Plugins page.", f"color: {DISABLED_TEXT}; font-size: 11px;",
        ))

        actions = QHBoxLayout()
        actions.setSpacing(6)
        actions.addWidget(_button("Install from .zip…", self._install_zip))
        actions.addStretch(1)
        self._repo_btn = _button("", self._edit_repository)
        self._repo_btn.setToolTip("The repository's index address (https://…/index.json)")
        actions.addWidget(self._repo_btn)
        self._browse_btn = _button("Browse Repository", self._browse)
        actions.addWidget(self._browse_btn)
        root.addLayout(actions)

        self._message = _label("", f"color: {TEXT_COLOR}; font-weight: 600;")
        root.addWidget(self._message)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        root.addWidget(scroll, stretch=1)
        body = QWidget()
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(0, 0, 4, 0)
        self._body.setSpacing(6)
        scroll.setWidget(body)
        self._show_repository_url()
        self._refresh()

    def bind(self, manager):
        self._manager = manager
        manager.changed.connect(self._refresh)
        self._refresh()

    def revert(self):
        """Nothing pending here (changes apply right away)."""
        self._show_message("")

    def _show_message(self, text, color=TEXT_COLOR):
        self._message.setText(text)
        self._message.setStyleSheet(f"color: {color}; font-weight: 600; background: transparent;")

    # -- lists ------------------------------------------------------------

    def _refresh(self):
        while self._body.count():
            item = self._body.takeAt(0)
            if item.widget() is not None:
                # Off-screen now: deleteLater alone leaves it drawn until the next event loop.
                item.widget().hide()
                item.widget().deleteLater()

        self._body.addWidget(_label("Installed", f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;"))
        # Built-in features have nothing to set here; a broken one is shown.
        installed = [p for p in (self._manager.installed() if self._manager is not None else [])
                     if not p.builtin or p.error]
        if not installed:
            self._body.addWidget(_label(
                "No plugins installed.", f"color: {DISABLED_TEXT};"
            ))
        for plugin in installed:
            self._body.addWidget(self._installed_row(plugin))

        if self._repository:
            self._body.addSpacing(8)
            self._body.addWidget(_label("Repository", f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;"))
            versions = {p.id: p.manifest.version for p in installed if p.manifest}
            for entry in self._repository:
                self._body.addWidget(self._repository_row(entry, versions.get(entry.id)))
        self._body.addStretch(1)

    def _row_frame(self):
        frame = QFrame()
        frame.setObjectName("pluginRow")
        frame.setStyleSheet(
            f"QFrame#pluginRow {{ border: 1px solid {BORDER}; border-radius: 6px; }}"
        )
        row = QHBoxLayout(frame)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)
        text = QVBoxLayout()
        text.setSpacing(2)
        row.addLayout(text, stretch=1)
        return frame, row, text

    def _installed_row(self, plugin):
        frame, row, text = self._row_frame()
        manifest = plugin.manifest
        if manifest is None:
            text.addWidget(_label(plugin.id, f"color: {TEXT_COLOR}; font-weight: 700;"))
            text.addWidget(_label(f"Can't be used: {plugin.error}", f"color: {STATUS_HIGH};"))
        else:
            title = f"{manifest.name}  {manifest.version}"
            if manifest.author:
                title += f"  ·  {manifest.author}"
            text.addWidget(_label(title, f"color: {TEXT_COLOR}; font-weight: 700;"))
            if manifest.license:
                license_label = _label(f"License: {manifest.license}", f"color: {DISABLED_TEXT}; font-size: 11px;")
                license_label.setTextFormat(Qt.PlainText)   # the plugin's own text: no markup
                text.addWidget(license_label)
            if manifest.description:
                text.addWidget(_label(manifest.description, f"color: {TEXT_COLOR};"))
            text.addWidget(_label(
                _permissions_text(manifest.permissions), f"color: {DISABLED_TEXT}; font-size: 11px;"
            ))
            enabled = self._manager.is_enabled(plugin.id)
            toggle = _button("Enabled" if enabled else "Enable",
                             lambda _c=False, p=plugin: self._toggle(p), TOGGLE_STYLE)
            toggle.setCheckable(True)
            toggle.setChecked(enabled)
            toggle.setMinimumWidth(110)
            row.addWidget(toggle, alignment=Qt.AlignTop)
        if plugin.builtin:
            return frame
        remove = _button("Uninstall", lambda _c=False, p=plugin: self._uninstall(p), STOP_BUTTON_STYLE)
        row.addWidget(remove, alignment=Qt.AlignTop)
        return frame

    def _repository_row(self, entry, installed_version):
        frame, row, text = self._row_frame()
        text.addWidget(_label(f"{entry.name}  {entry.version}", f"color: {TEXT_COLOR}; font-weight: 700;"))
        if entry.description:
            text.addWidget(_label(entry.description, f"color: {TEXT_COLOR};"))
        if self._manager is not None and self._manager.is_builtin(entry.id):
            label, enabled = "Built in", False
        elif installed_version == entry.version:
            label, enabled = "Installed", False
        elif installed_version:
            label, enabled = f"Update ({installed_version} → {entry.version})", True
        else:
            label, enabled = "Install", True
        btn = _button(label, lambda _c=False, e=entry: self._install_entry(e))
        btn.setEnabled(enabled and not self._busy)
        row.addWidget(btn, alignment=Qt.AlignTop)
        return frame

    # -- actions ----------------------------------------------------------

    def _toggle(self, plugin):
        enable = not self._manager.is_enabled(plugin.id)
        if enable and not ask_confirm(
            self, "Enable Plugin",
            f"Enable {plugin.manifest.name} {plugin.manifest.version}?\n\n"
            f"It may:\n{_permissions_text(plugin.manifest.permissions)}\n\n{_TRUST_TEXT}",
            confirm="Enable", cancel="Cancel",
        ):
            self._refresh()
            return
        if self._manager.set_enabled(plugin.id, enable):
            self._show_message(
                f"{plugin.manifest.name} {'enabled' if enable else 'disabled'}."
            )
        else:
            self._show_message(
                f"{plugin.manifest.name} couldn't start - see the Problems tab.", STATUS_HIGH
            )

    def _uninstall(self, plugin):
        name = plugin.manifest.name if plugin.manifest else plugin.id
        if not ask_confirm(
            self, "Uninstall Plugin", f"Uninstall {name} and delete its folder?",
            confirm="Uninstall", cancel="Cancel", destructive=True,
        ):
            return
        try:
            self._manager.uninstall(plugin.id)
        except InstallError as exc:
            show_error(self, "Uninstall Plugin", str(exc))
            return
        self._show_message(f"{name} uninstalled.")

    def _install_zip(self):
        if self._manager is None:
            return
        # Zips from the plugins folder (put them there, or copy one in
        # from USB here) or straight from a USB stick. The folder's
        # sub-folders are the installed plugins - not listed.
        path = FileBrowserDialog.get_open_path(
            self, self._manager.plugins_dir, title="Install Plugin", extensions=(".zip",),
            confirm="Install", copy_from_usb=False, root_label="Plugins", root_folders=False,
            details=(("Version", installer.zip_version), ("Date", installer.file_date)),
        )
        if path is None:
            return
        try:
            manifest = installer.peek_zip(path)
        except InstallError as exc:
            show_error(self, "Install Plugin", str(exc))
            return
        self._confirm_and_install(manifest, lambda replace: self._manager.install_zip(path, replace))

    def _confirm_and_install(self, manifest, install):
        try:
            self._manager.refuse_builtin(manifest)
        except InstallError as exc:
            show_error(self, "Install Plugin", str(exc))
            return
        current = self._manager.get(manifest.id)
        if current is not None and current.manifest is not None:
            question = (f"Replace {current.manifest.name} {current.manifest.version} "
                        f"with {manifest.version}?")
        else:
            question = f"Install {manifest.name} {manifest.version}?"
        if not ask_confirm(
            self, "Install Plugin",
            f"{question}\n\nIt asks to:\n{_permissions_text(manifest.permissions)}\n\n{_TRUST_TEXT}",
            confirm="Install", cancel="Cancel",
        ):
            return
        try:
            result = install(current is not None)
        except (InstallError, FileExistsError) as exc:
            text = f"{manifest.name} is already installed." if isinstance(exc, FileExistsError) else str(exc)
            show_error(self, "Install Plugin", text)
            return
        enabled = self._manager.is_enabled(result.id)
        self._show_message(
            f"{result.name} {result.version} installed."
            + ("" if enabled else " Enable it below to use it.")
        )

    # -- repository -------------------------------------------------------

    def _repository_url(self):
        value = QSettings(ORG, APP).value(_REPOSITORY_KEY, "")
        return value if isinstance(value, str) else ""

    def _show_repository_url(self):
        url = self._repository_url()
        self._repo_btn.setText(f"Repository: {url[:40]}{'…' if len(url) > 40 else ''}" if url
                               else "Set Repository…")

    def _edit_repository(self):
        url = ask_text(self, "Plugin Repository",
                       "Index address (https://…/index.json):",
                       self._repository_url(), "Save", installer.check_url)
        if url is not None:
            QSettings(ORG, APP).setValue(_REPOSITORY_KEY, url)
            self._show_repository_url()

    def _set_busy(self, busy, text=""):
        self._busy = busy
        self._browse_btn.setEnabled(not busy)
        if text:
            self._show_message(text)

    def _browse(self):
        url = self._repository_url()
        if not url:
            self._edit_repository()
            url = self._repository_url()
            if not url:
                return
        self._pending = ("index", None)
        self._set_busy(True, "Reading the repository…")
        self._worker.run(lambda: installer.fetch_index(url))

    def _install_entry(self, entry):
        if self._manager is None or self._busy:
            return
        self._pending = ("download", entry)
        self._set_busy(True, f"Downloading {entry.name}…")
        self._worker.run(lambda: installer.download_entry(entry))

    def _on_worker_done(self, result, error):
        kind, entry = self._pending or (None, None)
        self._pending = None
        self._set_busy(False)
        if error is not None:
            self._show_message(error, STATUS_HIGH)
            return
        if kind == "index":
            self._repository = result
            self._show_message(
                f"{len(result)} plugin(s) in the repository." if result
                else "The repository lists no plugins."
            )
            self._refresh()
        elif kind == "download":
            manifest = installer.read_zip(result)[0]
            self._confirm_and_install(
                manifest, lambda replace: self._manager.install_bytes(result, replace)
            )
            self._refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh()


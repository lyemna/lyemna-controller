# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Load File browser: the nc_files folder and a USB drive side by side,
with folder/file management and copying between the two. Replaces the
native file dialog, which is unusable on the touchscreen.

    path = FileBrowserDialog.get_open_path(parent)

A program picked on the USB drive is first copied into the nc_files
folder and that copy is returned, so pulling the stick mid-run can't cut
the program off under LinuxCNC.
"""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from .. import file_manager as fm
from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_STYLE,
    COMBO_STYLE,
    DISABLED_TEXT,
    PANEL_BG,
    STOP_BUTTON_STYLE,
    TEXT_COLOR,
    WIDE_BUTTON_PADDING,
    ACCENT_SELECTION,
    TEXT_STRONG,
)
from .icons import icon
from .message_dialog import (
    FramelessDialog,
    ask_confirm,
    ask_text,
    dialog_button,
    show_error,
    title_label,
)

_USB_POLL_MS = 2000
_PANEL_MAX_SIZE = QSize(1180, 720)
_HOST_FRACTION = 0.94
_ROW_HEIGHT = 40
_ROW_ICON_SIZE = 22
_TOOLBAR_BUTTON_HEIGHT = 40
_PANE_HEADER_HEIGHT = 34
_FAILED = object()  # FileBrowserDialog._run's result when the operation failed

_TREE_STYLE = (
    "QTreeWidget {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; border: none; outline: none;"
    "}"
    f"QTreeWidget::item {{ height: {_ROW_HEIGHT}px; border: none; padding: 0 4px; }}"
    f"QTreeWidget::item:selected {{ background-color: {ACCENT_SELECTION}; color: {TEXT_STRONG}; }}"
    f"QTreeWidget::item:disabled {{ color: {DISABLED_TEXT}; }}"
    "QHeaderView::section {"
    f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; font-weight: 700; "
    f"border: none; border-bottom: 1px solid {BORDER}; padding: 6px;"
    "}"
)

_TOOLBAR_STYLE = BUTTON_STYLE + WIDE_BUTTON_PADDING + (
    f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
)
_TOOLBAR_DANGER_STYLE = STOP_BUTTON_STYLE + WIDE_BUTTON_PADDING


def _format_size(size):
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _detail(text, path):
    """An extra column's text for a file; a file it can't read shows "?"
    (a listing never fails because of one file)."""
    try:
        return str(text(path))
    except Exception:  # noqa: BLE001 - any reader error: the row still shows
        return "?"


class _FilePane(QFrame):
    """One side of the browser: a folder listing confined to `root`."""

    activated = Signal()       # tapped - this pane is now the one acted on
    selectionChanged = Signal()
    fileChosen = Signal(object)  # Path of a file double-tapped

    def __init__(self, header_widget, extensions=fm.GCODE_EXTENSIONS, folders=True, details=(), parent=None):
        super().__init__(parent)
        self.setObjectName("filePane")
        self.root = None
        self.folder = None
        self._extensions = extensions
        self._folders = folders
        # Extra columns between Name and Size: (header, text of a file's Path).
        self._details = tuple(details)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addWidget(header_widget)

        path_row = QHBoxLayout()
        self._up_btn = QPushButton("Up")
        self._up_btn.setIcon(icon("arrow_up.svg"))
        self._up_btn.setStyleSheet(_TOOLBAR_STYLE)
        self._up_btn.setMinimumHeight(_TOOLBAR_BUTTON_HEIGHT)
        self._up_btn.clicked.connect(self.go_up)
        path_row.addWidget(self._up_btn)
        self._path_label = QLabel()
        self._path_label.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        path_row.addWidget(self._path_label, stretch=1)
        layout.addLayout(path_row)

        self._tree = QTreeWidget()
        self._tree.setStyleSheet(_TREE_STYLE)
        headers = ["Name"] + [header for header, _text in self._details] + ["Size"]
        self._size_column = len(headers) - 1
        self._tree.setColumnCount(len(headers))
        self._tree.setHeaderLabels(headers)
        self._tree.setRootIsDecorated(False)
        self._tree.setIconSize(QSize(_ROW_ICON_SIZE, _ROW_ICON_SIZE))
        self._tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, len(headers)):
            self._tree.header().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self._tree.header().setStretchLastSection(False)
        self._tree.itemSelectionChanged.connect(self.selectionChanged.emit)
        self._tree.itemDoubleClicked.connect(self._on_double_clicked)
        self._tree.viewport().installEventFilter(self)
        layout.addWidget(self._tree, stretch=1)

        self.set_active(False)

    def eventFilter(self, watched, event):
        if event.type() == event.Type.MouseButtonPress:
            self.activated.emit()
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        self.activated.emit()
        super().mousePressEvent(event)

    def set_active(self, active):
        color = ACCENT if active else BORDER
        self.setStyleSheet(
            f"QFrame#filePane {{ background-color: {PANEL_BG}; "
            f"border: 1px solid {color}; border-radius: 6px; }}"
        )

    def set_root(self, root, placeholder=""):
        """Show `root` (None: an empty pane with `placeholder`)."""
        self.root = Path(root).resolve() if root is not None else None
        self.folder = self.root
        self._placeholder = placeholder
        self.refresh()

    def refresh(self, select_path=None):
        """Re-list the current folder, keeping (or moving to) a selection."""
        keep = select_path or (self.selected_entry().path if self.selected_entry() else None)
        self._tree.clear()
        self._up_btn.setEnabled(self.folder is not None and self.folder != self.root)
        if self.root is None:
            self._path_label.setText("")
            item = QTreeWidgetItem([self._placeholder, ""])
            item.setFlags(Qt.NoItemFlags)
            self._tree.addTopLevelItem(item)
            self.selectionChanged.emit()
            return

        options = {"extensions": self._extensions, "folders": self._folders}
        try:
            entries = fm.list_folder(self.root, self.folder, **options)
        except OSError:
            # Folder vanished (deleted elsewhere, stick pulled): back to the top.
            self.folder = self.root
            try:
                entries = fm.list_folder(self.root, self.folder, **options)
            except OSError:
                entries = []

        relative = self.folder.relative_to(self.root)
        parts = [self.root.name or str(self.root)] + list(relative.parts)
        self._path_label.setText("  /  ".join(parts))
        self._path_label.setToolTip(str(self.folder))

        for entry in entries:
            details = ["" if entry.is_dir else _detail(text, entry.path) for _header, text in self._details]
            item = QTreeWidgetItem(
                [entry.path.name, *details, "" if entry.is_dir else _format_size(entry.size)]
            )
            item.setIcon(0, icon("folder.svg" if entry.is_dir else "file_gcode.svg"))
            item.setTextAlignment(self._size_column, Qt.AlignRight | Qt.AlignVCenter)
            item.setData(0, Qt.UserRole, entry)
            self._tree.addTopLevelItem(item)
            if keep is not None and entry.path == Path(keep):
                item.setSelected(True)
                self._tree.setCurrentItem(item)
        if not entries:
            item = QTreeWidgetItem(["(empty folder)", ""])
            item.setFlags(Qt.NoItemFlags)
            self._tree.addTopLevelItem(item)
        self.selectionChanged.emit()

    def selected_entry(self):
        items = self._tree.selectedItems()
        return items[0].data(0, Qt.UserRole) if items else None

    def enter(self, folder):
        self.folder = fm.ensure_inside(self.root, folder)
        self.refresh()

    def go_up(self):
        if self.folder is not None and self.folder != self.root:
            previous = self.folder
            self.folder = self.folder.parent
            self.refresh(select_path=previous)

    def _on_double_clicked(self, item, _column):
        entry = item.data(0, Qt.UserRole)
        if entry is None:
            return
        if entry.is_dir:
            self.enter(entry.path)
        else:
            self.fileChosen.emit(entry.path)


class FileBrowserDialog(FramelessDialog):

    def __init__(self, parent=None, nc_root=None, title="Load File",
                 extensions=fm.GCODE_EXTENSIONS, confirm="Load", copy_from_usb=True,
                 root_label="NC Files", root_folders=True, new_files=None, details=()):
        super().__init__(parent, title)
        self.chosen_path = None
        self._confirm = confirm
        # G-code is copied off a USB stick before loading (LinuxCNC reads
        # it while running); other files (plugin zips) are used in place.
        self._local_copy_of_usb = copy_from_usb
        self._nc_root = Path(nc_root or fm.default_nc_root())
        self._nc_root.mkdir(parents=True, exist_ok=True)
        self._drives = None  # unknown until the first poll

        layout = self.panel_layout
        layout.setSpacing(10)

        # -- title + refresh
        header = QHBoxLayout()
        header.addWidget(title_label(title))
        header.addStretch(1)
        self._refresh_btn = self._toolbar_button("Refresh", self._refresh_all)
        header.addWidget(self._refresh_btn)
        layout.addLayout(header)

        # -- actions
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self._new_folder_btn = self._toolbar_button("New Folder", self._new_folder)
        self._new_file_btn = self._toolbar_button("New File", self._new_file)
        self._rename_btn = self._toolbar_button("Rename", self._rename)
        self._delete_btn = self._toolbar_button("Delete", self._delete, _TOOLBAR_DANGER_STYLE)
        for btn in (self._new_folder_btn, self._new_file_btn, self._rename_btn, self._delete_btn):
            actions.addWidget(btn)
        # New .ngc files / folders make no sense where only files of one
        # kind are picked (the plugins folder: its sub-folders are plugins).
        # `new_files`: False where folders are fine but a new empty .ngc is
        # not (step_files).
        self._new_folder_btn.setVisible(root_folders)
        self._new_file_btn.setVisible(root_folders if new_files is None else new_files)
        actions.addStretch(1)
        self._to_usb_btn = self._toolbar_button("Copy to USB  →", self._copy_to_usb)
        self._from_usb_btn = self._toolbar_button("←  Copy from USB", self._copy_from_usb)
        self._eject_btn = self._toolbar_button("Eject USB", self._eject)
        self._eject_btn.setIcon(icon("usb.svg"))
        for btn in (self._to_usb_btn, self._from_usb_btn, self._eject_btn):
            actions.addWidget(btn)
        layout.addLayout(actions)

        # -- the two panes
        nc_header = QLabel(root_label)
        nc_header.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 700; background: transparent; padding: 4px 0;"
        )
        # Same height as the drive combo, so both panes' rows line up.
        nc_header.setFixedHeight(_PANE_HEADER_HEIGHT)
        self._nc_pane = _FilePane(nc_header, extensions, root_folders, details)

        self._drive_combo = QComboBox()
        self._drive_combo.setStyleSheet(COMBO_STYLE)
        self._drive_combo.setFixedHeight(_PANE_HEADER_HEIGHT)
        self._drive_combo.currentIndexChanged.connect(self._on_drive_selected)
        self._usb_pane = _FilePane(self._drive_combo, extensions, details=details)

        panes = QHBoxLayout()
        panes.setSpacing(10)
        panes.addWidget(self._nc_pane, stretch=1)
        panes.addWidget(self._usb_pane, stretch=1)
        layout.addLayout(panes, stretch=1)

        for pane in (self._nc_pane, self._usb_pane):
            pane.activated.connect(lambda p=pane: self._set_active_pane(p))
            pane.selectionChanged.connect(self._update_buttons)
            pane.fileChosen.connect(lambda path, p=pane: self._choose(p, path))

        # -- status + Cancel / Load
        bottom = QHBoxLayout()
        self._status = QLabel("")
        self._status.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        bottom.addWidget(self._status, stretch=1)
        cancel_btn = dialog_button("Cancel", "reject")
        cancel_btn.clicked.connect(self.reject)
        bottom.addWidget(cancel_btn)
        self._load_btn = dialog_button(confirm, "accept")
        self._load_btn.clicked.connect(self._on_load_clicked)
        bottom.addWidget(self._load_btn)
        layout.addLayout(bottom)

        self._active_pane = self._nc_pane
        self._nc_pane.set_active(True)
        self._nc_pane.set_root(self._nc_root)
        self._poll_usb()

        # Drives come and go while the dialog is open.
        self._usb_timer = QTimer(self)
        self._usb_timer.setInterval(_USB_POLL_MS)
        self._usb_timer.timeout.connect(self._poll_usb)
        self._usb_timer.start()

        self._fit_to_host()

    @classmethod
    def get_open_path(cls, parent=None, nc_root=None, **options):
        """Path of the program to load (always inside nc_files), or None.
        `options` (title, extensions, confirm, copy_from_usb, root_label,
        root_folders, new_files, details) pick other files from `nc_root`,
        e.g. a plugin .zip from the plugins folder; `details` adds columns
        between Name and Size, each (header, function of the file's Path
        giving its text)."""
        dialog = cls(parent, nc_root, **options)
        return dialog.chosen_path if dialog.exec() == cls.Accepted else None

    # -- layout helpers --------------------------------------------------

    def _toolbar_button(self, text, slot, style=_TOOLBAR_STYLE):
        btn = QPushButton(text)
        btn.setStyleSheet(style)
        btn.setMinimumHeight(_TOOLBAR_BUTTON_HEIGHT)
        btn.clicked.connect(slot)
        return btn

    def _fit_to_host(self):
        host = self.parentWidget().window() if self.parentWidget() is not None else None
        size = _PANEL_MAX_SIZE
        if host is not None:
            size = size.boundedTo(host.size() * _HOST_FRACTION)
        self.panel.setFixedSize(size)

    # -- state -------------------------------------------------------------

    def _usb_root(self):
        return self._usb_pane.root

    def _set_active_pane(self, pane):
        self._active_pane = pane
        self._nc_pane.set_active(pane is self._nc_pane)
        self._usb_pane.set_active(pane is self._usb_pane)
        self._update_buttons()

    def _update_buttons(self):
        pane = self._active_pane
        entry = pane.selected_entry()
        has_root = pane.root is not None
        for btn in (self._new_folder_btn, self._new_file_btn):
            btn.setEnabled(has_root)
        self._rename_btn.setEnabled(entry is not None)
        self._delete_btn.setEnabled(entry is not None)

        usb = self._usb_root() is not None
        self._to_usb_btn.setEnabled(usb and self._nc_pane.selected_entry() is not None)
        self._from_usb_btn.setEnabled(usb and self._usb_pane.selected_entry() is not None)
        self._eject_btn.setEnabled(usb)

        self._load_btn.setText("Open" if entry is not None and entry.is_dir else self._confirm)
        self._load_btn.setEnabled(entry is not None)

    def _set_status(self, text):
        self._status.setText(text)

    def _run(self, title, action):
        """Run a file operation; errors become an error dialog. Returns
        the action's result, or _FAILED."""
        error = None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = action()
        except (OSError, ValueError, RuntimeError) as exc:
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            show_error(self, title, str(error))
            return _FAILED
        return result

    # -- USB ---------------------------------------------------------------

    def _poll_usb(self):
        drives = fm.find_usb_drives()
        if drives == self._drives:
            return
        current = self._usb_root()
        self._drives = drives
        self._drive_combo.blockSignals(True)
        self._drive_combo.clear()
        for drive in drives:
            self._drive_combo.addItem(icon("usb.svg"), drive.label)
        self._drive_combo.setEnabled(bool(drives))
        if not drives:
            self._drive_combo.addItem("USB")
        mounts = [d.mount.resolve() for d in drives]
        index = mounts.index(current) if current in mounts else 0
        self._drive_combo.setCurrentIndex(index)
        self._drive_combo.blockSignals(False)
        if current not in mounts or current is None:
            self._on_drive_selected(index)

    def _on_drive_selected(self, index):
        if 0 <= index < len(self._drives):
            self._usb_pane.set_root(self._drives[index].mount)
        else:
            self._usb_pane.set_root(None, "Insert a USB drive")
            if self._active_pane is self._usb_pane:
                self._set_active_pane(self._nc_pane)
        self._update_buttons()

    def _current_drive(self):
        index = self._drive_combo.currentIndex()
        return self._drives[index] if 0 <= index < len(self._drives) else None

    def _eject(self):
        drive = self._current_drive()
        if drive is None:
            return
        if self._run("Eject USB", lambda: fm.eject_usb(drive)) is _FAILED:
            return
        self._set_status(f"{drive.label} ejected - safe to remove.")
        self._poll_usb()

    # -- actions -----------------------------------------------------------

    def _refresh_all(self):
        self._poll_usb()
        self._nc_pane.refresh()
        self._usb_pane.refresh()
        self._set_status("")

    def _new_folder(self):
        pane = self._active_pane
        name = ask_text(self, "New Folder", "Folder name:", "New folder", "Create", fm.validate_name)
        if name is None:
            return
        created = self._run("New Folder", lambda: fm.create_folder(pane.root, pane.folder, name))
        if created is not _FAILED:
            pane.refresh(select_path=created)

    def _new_file(self):
        pane = self._active_pane
        name = ask_text(
            self, "New File", "File name (.ngc is added if no extension):",
            "program.ngc", "Create", fm.validate_name,
        )
        if name is None:
            return
        created = self._run("New File", lambda: fm.create_file(pane.root, pane.folder, name))
        if created is not _FAILED:
            pane.refresh(select_path=created)

    def _rename(self):
        pane = self._active_pane
        entry = pane.selected_entry()
        if entry is None:
            return
        name = ask_text(
            self, "Rename", f"New name for “{entry.path.name}”:",
            entry.path.name, "Rename", fm.validate_name,
        )
        if name is None or name == entry.path.name:
            return
        renamed = self._run("Rename", lambda: fm.rename(pane.root, entry.path, name))
        if renamed is not _FAILED:
            pane.refresh(select_path=renamed)

    def _delete(self):
        pane = self._active_pane
        entry = pane.selected_entry()
        if entry is None:
            return
        what = (
            f"Delete the folder “{entry.path.name}” and everything in it?"
            if entry.is_dir else f"Delete “{entry.path.name}”?"
        )
        if not ask_confirm(self, "Delete", what + "\nThis can't be undone.",
                           confirm="Delete", cancel="Cancel", destructive=True):
            return
        if self._run("Delete", lambda: fm.delete(pane.root, entry.path)) is not _FAILED:
            pane.refresh()

    def _copy(self, title, src_pane, dst_pane, path=None):
        """Copy `path` (default: src_pane's selection) into dst_pane's
        folder, asking before replacing. The new path, or None."""
        if path is None:
            entry = src_pane.selected_entry()
            path = entry.path if entry is not None else None
        if path is None or dst_pane.root is None:
            return None
        name = Path(path).name
        target = dst_pane.folder / name
        overwrite = False
        if target.exists():
            if not ask_confirm(
                self, title, f"“{name}” already exists there. Replace it?",
                confirm="Replace", cancel="Cancel", destructive=True,
            ):
                return None
            overwrite = True
        copied = self._run(title, lambda: fm.copy_into(
            src_pane.root, path, dst_pane.root, dst_pane.folder, overwrite
        ))
        if copied is _FAILED:
            return None
        dst_pane.refresh(select_path=copied)
        self._set_status(f"Copied {name}.")
        return copied

    def _copy_to_usb(self):
        self._copy("Copy to USB", self._nc_pane, self._usb_pane)

    def _copy_from_usb(self):
        self._copy("Copy from USB", self._usb_pane, self._nc_pane)

    # -- load ------------------------------------------------------------

    def _on_load_clicked(self):
        pane = self._active_pane
        entry = pane.selected_entry()
        if entry is None:
            return
        if entry.is_dir:
            pane.enter(entry.path)
        else:
            self._choose(pane, entry.path)

    def _choose(self, pane, path):
        if pane is self._usb_pane and self._local_copy_of_usb:
            # Run from a local copy: LinuxCNC reads the file while it runs.
            copied = self._copy("Load from USB", self._usb_pane, self._nc_pane, path)
            if copied is None:
                return
            path = copied
        self.chosen_path = Path(path)
        self.accept()

# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Projects in the Design section: the top bar's project strip
(ProjectBar), the Start page and the Design page work through this.

New, Open, Import, Save, Save As, Close, the tabs, Undo / Redo. The open
projects live in ProjectSession (kept through a UI rebuild); this object
is rebuilt with the UI and holds nothing of its own.

One Design page shows the current project. Switching tabs keeps the page's
state (the design being edited, Undo / Redo, the selection) in the tab
left and puts back the other's, so each tab keeps its own history.

Saving writes the part, the view shown (2D or 3D) and a preview picture
of it (the 3D view's, else the 2D drawing's) into a .lyp file in
design_files (project.py), then adds it to the recent list.
"""

from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from .. import file_manager
from .. import project as pj
from ..nccam import design as d
from ..project_session import START
from ..theme import APP_BG
from .file_browser_dialog import FileBrowserDialog
from .message_dialog import ask_choice, ask_confirm, ask_text, show_error

_STEP_EXTENSIONS = (".step", ".stp")


def png_bytes(image, size=QSize(*pj.THUMBNAIL_SIZE)):
    """`image` (QImage) as PNG bytes, scaled down to fit `size`, flattened
    on the view's background (a GL picture can be see-through); None if
    empty or over the file's limit."""
    if image is None or image.isNull():
        return None
    if image.width() > size.width() or image.height() > size.height():
        image = image.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    flat = QImage(image.size(), QImage.Format_RGB888)
    flat.fill(QColor(APP_BG))
    painter = QPainter(flat)
    painter.drawImage(0, 0, image)
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    flat.save(buffer, "PNG")
    png = bytes(data.data())
    try:
        return pj.check_png(png) or None
    except pj.ProjectError:
        return None


class ProjectController(QObject):
    # Show the Design section (a tab picked, or a project opened, from ncCam).
    designRequested = Signal()
    # Import… picked a STEP file: ncCam opens it.
    stepImportRequested = Signal(str)

    def __init__(self, session, panel, area, canvas, start_page, bar, parent_widget, feed=None):
        # Owned by the Start page: rebuilt with the UI, never piled up on
        # the window that outlives it.
        super().__init__(start_page)
        self.session = session
        self.panel = panel
        self.area = area
        self.canvas = canvas
        self.start_page = start_page
        self.bar = bar
        self._window = parent_widget
        self._feed = feed
        self._shown = START          # the tab whose state the page holds now
        self._last_project = START   # Back on the Start page shows it again
        bar.actionRequested.connect(self.do)
        bar.tabSelected.connect(self.select)
        bar.tabCloseRequested.connect(self.close)
        start_page.actionRequested.connect(self.do)
        start_page.openRequested.connect(self.open_path)
        start_page.sampleRequested.connect(self.open_sample)
        panel.edited.connect(self._on_edited)
        session.changed.connect(self._refresh_bar)
        if feed is not None:
            feed.historyChanged.connect(self._on_history)
        area.modeChanged.connect(self._on_mode_changed)
        bar.extra_actions = self.file_actions
        self.restore()

    # -- the UI being rebuilt ----------------------------------------------------

    def stash(self):
        """Keep the page's state in the current tab (before a rebuild)."""
        doc = self.session.document(self._shown)
        if doc is not None:
            doc.state = self.panel.state()
            doc.project.view = self._view()

    def restore(self):
        """Show the session's current tab on a new page (after a rebuild,
        or at the start)."""
        self._shown = START
        self._load(self.session.current)
        self._refresh_bar()
        self.refresh_start_page()

    # -- actions ---------------------------------------------------------------------

    def do(self, action):
        handler = {
            "new": self.new_part, "open": self.open_dialog, "import": self.import_dialog,
            "save": self.save, "save_as": self.save_as, "close": self.close_current,
            "start": self.show_start, "back": self.back, "undo": self.undo, "redo": self.redo,
        }.get(action)
        if handler is not None:
            handler()

    def new_part(self):
        names = {doc.project.name for doc in self.session.documents}
        name, n = "Untitled", 1
        while name in names:
            n += 1
            name = f"Untitled {n}"
        self.open_project(pj.new_part(name))

    def open_dialog(self):
        root = pj.default_root()
        root.mkdir(parents=True, exist_ok=True)
        path = FileBrowserDialog.get_open_path(
            self._window, root, title="Open Project", extensions=(pj.EXTENSION, d.EXTENSION),
            confirm="Open", root_label="Designs", new_files=False, copy_from_usb=True,
        )
        if path is not None:
            self.open_path(str(path))

    def import_dialog(self):
        root = pj.default_root()
        root.mkdir(parents=True, exist_ok=True)
        path = FileBrowserDialog.get_open_path(
            self._window, root, title="Import", extensions=(d.EXTENSION, *_STEP_EXTENSIONS),
            confirm="Import", root_label="Designs", new_files=False, copy_from_usb=True,
        )
        if path is None:
            return
        path = Path(path)
        if path.suffix.lower() in _STEP_EXTENSIONS:
            # A STEP part has no features to edit: ncCam plans it as it is.
            self.stepImportRequested.emit(str(path))
            return
        try:
            project = pj.from_design_file(path)
        except pj.ProjectError as exc:
            show_error(self._window, "Import", str(exc))
            return
        # A new project (Save asks where): the .lyd stays as it was.
        self.open_project(project)

    def open_path(self, path):
        path = Path(path)
        index = self.session.index_of_path(path)
        if index is not None:
            self.select(index)
            return
        try:
            project = pj.load(path)
        except pj.ProjectError as exc:
            pj.forget_recent(path)
            self.refresh_start_page()
            show_error(self._window, "Open Project", str(exc))
            return
        # A design file opens as a new project; saving makes a .lyp.
        keep = path if path.suffix.lower() == pj.EXTENSION else None
        self.open_project(project, keep)
        if keep is not None:
            pj.add_recent(path)
            self.refresh_start_page()

    def open_sample(self, path):
        """A sample as a new, unsaved copy: the sample stays as shipped."""
        try:
            project = pj.load(path)
        except pj.ProjectError as exc:
            show_error(self._window, "Open Sample", str(exc))
            return
        project.created = project.modified = ""
        self.open_project(project)

    def open_project(self, project, path=None):
        try:
            index = self.session.add(project, path)
        except pj.ProjectError as exc:
            show_error(self._window, "Open Project", str(exc))
            return
        self.select(index)

    def select(self, index):
        """Show a project's tab (or the Start page, START)."""
        if index == self.session.current and index == self._shown:
            if index != START:
                self.designRequested.emit()
            return
        self.stash()
        self.session.set_current(index)
        self._load(index)
        self._refresh_bar()
        if index == START:
            self.refresh_start_page()
        else:
            self.designRequested.emit()

    def show_start(self):
        self.select(START)

    def back(self):
        if self.session.document(self._last_project) is not None:
            self.select(self._last_project)

    def close_current(self):
        if self.session.current != START:
            self.close(self.session.current)

    def close(self, index):
        doc = self.session.document(index)
        if doc is None:
            return
        if doc.dirty:
            if index != self._shown:
                self.select(index)          # the one asked about shows
            choice = ask_choice(self._window, "Close Project",
                                f"“{doc.title}” has changes that aren't saved.",
                                ("Don't Save", "Save"), default="Save")
            if choice is None:
                return
            if choice == "Save" and not self.save():
                return
            index = self.session.documents.index(doc)
        if index == self._shown:
            self._shown = START             # its state goes with it
        if self._last_project == index:
            self._last_project = START
        elif self._last_project > index:
            self._last_project -= 1
        if self._shown > index:
            self._shown -= 1
        self.session.close(index)
        if self.session.current != self._shown:
            self._load(self.session.current)
        self._refresh_bar()
        self.refresh_start_page()

    def confirm_quit(self):
        """True when no project has unsaved changes, or the operator
        chooses to quit without saving them."""
        dirty = self.session.dirty_documents()
        if not dirty:
            return True
        names = ", ".join(f"“{doc.title}”" for doc in dirty[:4]) + ("…" if len(dirty) > 4 else "")
        return ask_confirm(self._window, "Unsaved Projects",
                           f"{names} {'has' if len(dirty) == 1 else 'have'} changes that aren't saved. "
                           "Quit without saving?", confirm="Quit", cancel="Cancel", destructive=True)

    # -- saving ----------------------------------------------------------------------

    def save(self):
        """Save the current project (asks where the first time); True when
        written."""
        doc = self.session.document()
        if doc is None:
            return False
        if doc.path is None or doc.path.suffix.lower() != pj.EXTENSION:
            return self.save_as()
        return self._write(doc, doc.path)

    def save_as(self):
        doc = self.session.document()
        if doc is None:
            return False
        root = pj.default_root()
        root.mkdir(parents=True, exist_ok=True)
        name = ask_text(self._window, "Save Project", f"File name in design_files ({pj.EXTENSION} is added):",
                        Path(pj.file_name(self.panel.design().name or doc.title)).stem, "Save",
                        file_manager.validate_name)
        if name is None:
            return False
        if not name.lower().endswith(pj.EXTENSION):
            name += pj.EXTENSION
        try:
            path = file_manager.ensure_inside(root, root / name)
        except ValueError as exc:
            show_error(self._window, "Save Project", str(exc))
            return False
        other = self.session.index_of_path(path)
        if other is not None and self.session.document(other) is not doc:
            show_error(self._window, "Save Project", f"“{path.name}” is open in another tab: close it first.")
            return False
        if path.exists() and path != doc.path and not ask_confirm(
            self._window, "Save Project", f"“{path.name}” already exists. Replace it?",
            confirm="Replace", cancel="Cancel", destructive=True,
        ):
            return False
        return self._write(doc, path)

    def _write(self, doc, path):
        project = doc.project
        project.design = self.panel.design().copy()
        project.name = project.design.name or project.name
        project.view = self._view()
        picture = self.thumbnail()
        if picture:
            project.thumbnail = picture
        try:
            pj.save(project, path)
        except (OSError, pj.ProjectError) as exc:
            show_error(self._window, "Save Project", f"Could not save {Path(path).name}: {exc}")
            return False
        doc.path = Path(path)
        self.session.set_dirty(self.session.documents.index(doc), False)
        self.session.changed.emit()
        pj.add_recent(path)
        self.panel.show_message(f"Saved: design_files/{doc.path.name}")
        return True

    def thumbnail(self):
        """The view shown as a preview picture (PNG bytes), or None when it
        isn't on screen (nothing to take)."""
        if not self.area.isVisible():
            return None
        if self.area.show_3d():
            view = self.area.view()
            for widget in [view, *view.findChildren(QWidget)] if view is not None else ():
                snapshot = getattr(widget, "snapshot_png", None)
                if callable(snapshot):
                    data = snapshot()
                    image = QImage.fromData(data, "PNG") if data else None
                    return png_bytes(image)
            return None
        return png_bytes(self.canvas.grab().toImage())

    def file_actions(self):
        """The design view's own File menu entries (a plugin's
        CadDesignView: Export STEP…), with or without the 3D view shown."""
        if self.session.document(self._shown) is None or not self.area.has_view():
            return []
        view = self.area.view()
        provider = getattr(view, "file_actions", None)
        return list(provider()) if callable(provider) else []

    # -- undo / redo -------------------------------------------------------------------

    def _view_history(self):
        """The 3D view's own Undo / Redo (the sketch's while sketching, a
        plugin's CadDesignView), when it shows and has one."""
        if not self.area.show_3d():
            return None
        view = self.area.view()
        return view if view is not None and callable(getattr(view, "undo", None)) else None

    def undo(self):
        target = self._view_history() or self.panel
        target.undo()
        self._refresh_history()

    def redo(self):
        target = self._view_history() or self.panel
        target.redo()
        self._refresh_history()

    def _on_history(self, _can_undo=None, _can_redo=None):
        self._refresh_history()

    def _refresh_history(self):
        if self.session.current == START:
            self.bar.set_history(False, False)
        elif self._view_history() is not None:
            # A sketch's own steps don't report here: both stay ready.
            self.bar.set_history(True, True)
        else:
            self.bar.set_history(self.panel.can_undo(), self.panel.can_redo())

    # -- showing ---------------------------------------------------------------------

    def _view(self):
        return "3d" if self.area.has_view() and self.area.show_3d() else "2d"

    def _load(self, index):
        """Put tab `index`'s project on the page."""
        doc = self.session.document(index)
        self._shown = index if doc is not None else START
        if doc is None:
            return
        self._last_project = index
        if doc.state is not None:
            try:
                self.panel.set_state(doc.state)
            except (d.DesignError, KeyError, TypeError, ValueError):
                self.panel.set_design(doc.project.design.copy())
        else:
            self.panel.set_design(doc.project.design.copy())
        doc.state = None
        if self.area.has_view():
            self.area.set_show_3d(doc.project.view == "3d")

    def _on_edited(self):
        index = self._shown
        if self.session.document(index) is None:
            return
        self.session.set_name(index, self.panel.design().name)
        self.session.set_dirty(index, True)
        self._refresh_history()

    def _on_mode_changed(self, _show_3d):
        self._refresh_history()

    def _refresh_bar(self):
        tabs = [(doc.title, doc.dirty) for doc in self.session.documents]
        self.bar.set_tabs(tabs, self.session.current)
        self._refresh_history()
        back = self.session.document(self._last_project)
        self.start_page.set_back(back.title if back is not None else None)
        self.start_page.set_has_project(False)

    def refresh_start_page(self):
        recent = []
        for path in pj.load_recent():
            try:
                recent.append((path, pj.load(path)))
            except pj.ProjectError:
                continue
        self.start_page.show_projects(recent, pj.list_samples())

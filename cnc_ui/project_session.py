# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The projects open in the Design section (one tab each) and which one is
shown, or the Start page.

It lives with the machine side (main window __init__), not in a widget:
the pages are rebuilt (and their modules reloaded) on a theme change,
while the open projects, their unsaved edits and their Undo stay.

A document is a project plus where it is saved and the Design page's own
state for it (`state`: the design being edited, Undo / Redo, the
selection), kept while another tab is shown. The page (DesignPanel)
gives and takes that state; this file doesn't look inside it.
"""

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import project as pj

START = -1          # the Start page instead of a project
MAX_OPEN = 20       # tabs: each keeps its design and Undo in memory


class Document:
    def __init__(self, project, path=None):
        self.project = project
        self.path = Path(path) if path is not None else None
        self.dirty = False
        self.state = None           # the Design page's state while not shown

    @property
    def title(self):
        return self.project.name or (self.path.stem if self.path else "Untitled")


class ProjectSession(QObject):
    # The tabs changed: one added, closed, renamed, saved or edited.
    changed = Signal()
    # The tab shown: an index, or START.
    currentChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.documents = []
        self.current = START

    def document(self, index=None):
        index = self.current if index is None else index
        return self.documents[index] if 0 <= index < len(self.documents) else None

    def index_of_path(self, path):
        path = Path(path).resolve()
        for i, doc in enumerate(self.documents):
            if doc.path is not None and doc.path.resolve() == path:
                return i
        return None

    def can_open_more(self):
        return len(self.documents) < MAX_OPEN

    def add(self, project, path=None):
        """A new tab for `project` (not shown yet); its index."""
        if not self.can_open_more():
            raise pj.ProjectError(f"At most {MAX_OPEN} projects can be open: close one first.")
        self.documents.append(Document(project, path))
        self.changed.emit()
        return len(self.documents) - 1

    def close(self, index):
        """Remove a tab; the one shown moves to its neighbour, or Start."""
        if not 0 <= index < len(self.documents):
            return
        del self.documents[index]
        if self.current == index:
            self.current = min(index, len(self.documents) - 1) if self.documents else START
            self.changed.emit()
            self.currentChanged.emit(self.current)
            return
        if self.current > index:
            self.current -= 1
        self.changed.emit()

    def set_current(self, index):
        if index != START and not 0 <= index < len(self.documents):
            return
        if index != self.current:
            self.current = index
            self.currentChanged.emit(index)

    def set_dirty(self, index, dirty=True):
        doc = self.document(index)
        if doc is not None and doc.dirty != bool(dirty):
            doc.dirty = bool(dirty)
            self.changed.emit()

    def set_name(self, index, name):
        doc = self.document(index)
        if doc is not None and name and doc.project.name != name:
            doc.project.name = name
            self.changed.emit()

    def dirty_documents(self):
        return [doc for doc in self.documents if doc.dirty]

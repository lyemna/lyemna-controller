# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The one copy of the tool library (bits, holders, each tool's bit and
holder, the defaults), shared by the Tools page, the Settings dialog's
Tools category, both 3D views and ncCam. Every change goes through
update(), which validates and saves tool_library.json next to the ini,
then tells every view."""

import shutil

from PySide6.QtCore import QObject, Signal

from . import tool_library


class ToolLibraryStore(QObject):
    changed = Signal(object)    # tool_library.Library
    # For the Problems log (bad library file).
    problem = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.library = tool_library.default_library()
        self._path = None
        self._bad_file = False

    @property
    def path(self):
        return self._path

    def bind(self, bridge):
        self._path = bridge.ini_path.parent / tool_library.SETTINGS_FILE
        self.library, problem = tool_library.load_library(self._path)
        self._bad_file = problem is not None
        if problem:
            self.problem.emit(problem)
        self.changed.emit(self.library)

    def update(self, library):
        """Validate, save and publish `library`; LibraryError (a
        ValueError, with a message for the operator) keeps the old one."""
        library = library.validated()
        if library == self.library:
            return library
        if self._path is not None:
            if self._bad_file and self._path.exists():
                # The file that didn't load is kept beside the new one, so a
                # hand edit gone wrong can still be recovered.
                try:
                    shutil.copyfile(self._path, self._path.with_name(self._path.name + ".bad"))
                except OSError:
                    pass
            try:
                tool_library.save_library(self._path, library)
            except OSError as exc:
                raise tool_library.LibraryError(f"Could not save the tool library: {exc}") from exc
            self._bad_file = False
        self.library = library
        self.changed.emit(library)
        return library

    def set_tool(self, number, setup):
        return self.update(self.library.with_setup(number, setup))

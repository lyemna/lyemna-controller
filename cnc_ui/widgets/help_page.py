# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Help page (sidebar > Help), as tabs:

- Manual: the customer manual, docs/user/*.md, in the order of
  docs/user/README.md (the same files the repository and the website
  show), with a chapter list and a search over every chapter;
- G-code: docs/user/gcode-reference.md, with a search;
- Drawings: part drawings (PDF / images / SVG, drawing_viewer.py);
- Startup G-code: setup lines run at machine-on (startup_gcode.py);
- About: version and system.

Markdown is rendered by QTextBrowser from the file itself (setSource), so
relative images and links between chapters work as on the website.
"""

import platform
import re
import sys
from pathlib import Path

from PySide6.QtCore import QSize, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPalette, QTextDocument
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    CHECKBOX_STYLE,
    DISABLED_TEXT,
    PANEL_BG,
    START_LINE_ORANGE,
    STATUS_DOT_ACTIVE,
    TAB_STYLE,
    TEXT_COLOR,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
)
from ..version import APP_VERSION
from . import drawing_viewer as dv
from .drawing_viewer import DrawingViewer
from .gcode_editor import GcodeZoomBar
from .icons import icon

DOCS_DIR = Path(__file__).resolve().parents[2] / "docs" / "user"
MANUAL_INDEX = "README.md"
GCODE_REFERENCE = "gcode-reference.md"
WEBSITE = "https://www.lyemna.com"
SEARCH_MAX_LENGTH = 64
_BUTTON_HEIGHT = 38
_BASE_TEXT_PX = 14   # the documents' text at 100 % (the zoom bar)
_CORNER_HEIGHT = 30  # controls in the tab bar's corner, under its height
_LINK = re.compile(r"\]\(([\w.-]+\.md)(?:#[\w-]*)?\)")


def manual_chapters(docs_dir=DOCS_DIR):
    """[(title, path)]: the README first, then every chapter it links, in
    its order (each once, only files that exist)."""
    index = Path(docs_dir) / MANUAL_INDEX
    if not index.is_file():
        return []
    chapters = [index]
    for name in _LINK.findall(index.read_text(encoding="utf-8", errors="replace")):
        path = Path(docs_dir) / name
        if path.is_file() and path not in chapters:
            chapters.append(path)
    return [(chapter_title(path), path) for path in chapters]


def chapter_title(path):
    """The first "# " heading, else the file name."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.startswith("# "):
                    return line[2:].strip()
    except OSError:
        pass
    return Path(path).stem.replace("-", " ").capitalize()


def _field_style(miss=False):
    border = START_LINE_ORANGE if miss else BORDER
    return (
        f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; "
        f"border: 1px solid {border}; border-radius: 4px; padding: 2px 8px; }}"
        f"QLineEdit:focus {{ border: 1px solid {START_LINE_ORANGE if miss else ACCENT}; }}"
    )


def _button(text, slot):
    btn = QPushButton(text)
    btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
    btn.setFixedHeight(_BUTTON_HEIGHT)
    btn.clicked.connect(slot)
    return btn


class DocBrowser(QWidget):
    """A Markdown document (or a set of chapters) with Back, a chapter list
    and a search box: Find goes to the next match in the open chapter,
    then on into the following chapters."""

    def __init__(self, chapters, parent=None):
        super().__init__(parent)
        self._chapters = list(chapters)

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self._back_btn = _button("◀ Back", self._back)
        bar.addWidget(self._back_btn)
        self._chapter_combo = QComboBox()
        self._chapter_combo.setMinimumHeight(_BUTTON_HEIGHT)
        self._chapter_combo.setStyleSheet(
            f"QComboBox {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
            f"border-radius: 4px; padding: 2px 8px; }}"
        )
        for title, path in self._chapters:
            self._chapter_combo.addItem(title, str(path))
        self._chapter_combo.activated.connect(self._open_index)
        bar.addWidget(self._chapter_combo, stretch=1)
        # Hidden only, never setVisible(True): on a widget with no parent
        # yet that shows it as a window of its own (it flashed behind the
        # splash at start).
        if len(self._chapters) <= 1:
            self._chapter_combo.hide()
        if len(self._chapters) <= 1:
            bar.addStretch(1)
        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText("Search")
        self.search_field.setMaxLength(SEARCH_MAX_LENGTH)
        self.search_field.setClearButtonEnabled(True)
        self.search_field.setFixedSize(200, _BUTTON_HEIGHT)
        self.search_field.setStyleSheet(_field_style())
        self.search_field.returnPressed.connect(self.find_next)
        self.search_field.textChanged.connect(lambda _t: self.search_field.setStyleSheet(_field_style()))
        bar.addWidget(self.search_field)
        bar.addWidget(_button("Find", self.find_next))
        root.addLayout(bar)

        self.browser = QTextBrowser()
        # Links to the web open in the system browser (when there is one);
        # links between chapters stay here.
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(self._on_link)
        self.set_zoom(100)
        palette = self.browser.palette()
        palette.setColor(QPalette.Link, QColor(ACCENT))
        palette.setColor(QPalette.LinkVisited, QColor(ACCENT))
        self.browser.setPalette(palette)
        self.browser.sourceChanged.connect(self._on_source_changed)
        root.addWidget(self.browser, stretch=1)

        if self._chapters:
            self.open_path(self._chapters[0][1])
        else:
            self.browser.setPlainText(f"The documentation was not found ({DOCS_DIR}).")
        self._back_btn.setEnabled(False)

    def set_zoom(self, percent):
        """Text size in percent of the normal size. Through the font size
        (headings and code scale with it; screenshots keep their size)."""
        size = max(6.0, _BASE_TEXT_PX * percent / 100.0)
        self.browser.setStyleSheet(
            f"QTextBrowser {{ background-color: {PANEL_BG}; color: {TEXT_COLOR}; "
            f"border: 1px solid {BORDER}; border-radius: 4px; padding: 8px; font-size: {size:.1f}px; }}"
        )

    # -- navigation --------------------------------------------------------

    def open_path(self, path):
        self.browser.setSource(QUrl.fromLocalFile(str(path)), QTextDocument.MarkdownResource)

    def current_path(self):
        url = self.browser.source()
        return Path(url.toLocalFile()) if url.isLocalFile() else None

    def _open_index(self, index):
        self.open_path(self._chapters[index][1])

    def _back(self):
        self.browser.backward()

    def _on_link(self, url):
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
            return
        if url.isRelative() or url.isLocalFile():
            target = self.browser.source().resolved(url)
            path = Path(target.toLocalFile())
            # Only the manual's own folder: a link can't open other files.
            if path.suffix.lower() == ".md" and path.parent == DOCS_DIR and path.is_file():
                self.browser.setSource(target, QTextDocument.MarkdownResource)
                return
            if url.hasFragment() and not url.path():
                self.browser.scrollToAnchor(url.fragment())

    def _on_source_changed(self, _url):
        self._back_btn.setEnabled(self.browser.isBackwardAvailable())
        current = self.current_path()
        for i, (_title, path) in enumerate(self._chapters):
            if path == current:
                self._chapter_combo.setCurrentIndex(i)
                break

    # -- search ------------------------------------------------------------

    def find_next(self):
        """Next match of the search text: in this chapter after the
        cursor, then from the top of the following chapters (wrapping).
        False (orange field) when no chapter has it."""
        query = self.search_field.text().strip()[:SEARCH_MAX_LENGTH]
        if not query:
            return False
        if self.browser.find(query):
            return True
        order = self._following_chapters()
        for path in order:
            if self._chapter_contains(path, query):
                if path != self.current_path():
                    self.open_path(path)
                cursor = self.browser.textCursor()
                cursor.movePosition(cursor.MoveOperation.Start)
                self.browser.setTextCursor(cursor)
                if self.browser.find(query):
                    return True
        self.search_field.setStyleSheet(_field_style(miss=True))
        return False

    def _following_chapters(self):
        paths = [path for _t, path in self._chapters]
        current = self.current_path()
        if current in paths:
            i = paths.index(current)
            return paths[i + 1:] + paths[:i + 1]
        return paths

    @staticmethod
    def _chapter_contains(path, query):
        try:
            return query.lower() in Path(path).read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            return False


class StartupGcodePanel(QWidget):
    """Help > Startup G-code: edit, check and save the lines, or run them
    now (after a confirmation)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = None
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        title = QLabel("Startup G-code")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(title)
        intro = QLabel(
            "These lines are sent each time the machine is switched on, once every axis is "
            "homed. Use them to set the modes every program should start from. Only setup "
            "codes are allowed: no moves, no spindle, coolant or tool change."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        root.addWidget(intro)

        self.enabled_check = QCheckBox("Run at machine on")
        self.enabled_check.setStyleSheet(CHECKBOX_STYLE)
        root.addWidget(self.enabled_check)

        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("G21 G17 G90 G40 G49 G80 G94 G54   (mm, XY plane, absolute, no offsets)")
        self.editor.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
            f"border-radius: 4px; padding: 6px; font-family: 'DejaVu Sans Mono', monospace; font-size: 15px; }}"
        )
        self.editor.setMinimumHeight(180)
        root.addWidget(self.editor, stretch=1)

        allowed = QLabel(
            "Allowed: G17-G19, G20/G21, G40, G43 (H), G49, G54-G59.3, G61, G61.1, G64 (P, Q), "
            "G80, G90/G91, G90.1/G91.1, G93-G95, G97, M5, M9, M48, F, and comments."
        )
        allowed.setWordWrap(True)
        allowed.setStyleSheet(f"color: {DISABLED_TEXT}; font-size: 11px;")
        root.addWidget(allowed)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        root.addWidget(self.message)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._revert_btn = _button("Revert", self.revert)
        self._run_btn = _button("Run now", self.run_now)
        self._save_btn = _button("Save", self.save)
        for btn in (self._revert_btn, self._run_btn, self._save_btn):
            buttons.addWidget(btn)
        root.addLayout(buttons)
        self._set_enabled(False)

    def bind(self, store):
        self._store = store
        store.changed.connect(self._on_changed)
        self._on_changed(store.settings)
        self._set_enabled(True)

    def _set_enabled(self, enabled):
        for widget in (self.enabled_check, self.editor, self._revert_btn, self._run_btn, self._save_btn):
            widget.setEnabled(enabled)

    def _on_changed(self, settings):
        self.enabled_check.setChecked(settings.enabled)
        self.editor.setPlainText("\n".join(settings.lines))

    def _say(self, text, ok):
        self.message.setText(text)
        self.message.setStyleSheet(f"color: {STATUS_DOT_ACTIVE if ok else START_LINE_ORANGE}; font-weight: 600;")

    def revert(self):
        if self._store is not None:
            self._on_changed(self._store.settings)
            self._say("", True)

    def save(self):
        if self._store is None:
            return False
        try:
            settings = self._store.update(self.enabled_check.isChecked(), self.editor.toPlainText())
        except ValueError as exc:
            # Nothing saved: the last good lines stay in force.
            self._say(f"Not saved. {exc}", False)
            return False
        count = len(settings.lines)
        self._say(f"Saved ({count} line{'s' if count != 1 else ''}).", True)
        return True

    def run_now(self):
        if self._store is None:
            return
        if self.editor.toPlainText().strip() != "\n".join(self._store.settings.lines).strip():
            self._say("Save the lines first: Run now sends the saved ones.", False)
            return
        if not self._store.settings.lines:
            self._say("There are no lines to run.", False)
            return
        from .message_dialog import ask_confirm  # noqa: PLC0415
        if not ask_confirm(self, "Run startup G-code",
                           "Send the startup G-code to the machine now?\n\n"
                           + "\n".join(self._store.settings.lines), confirm="Run"):
            return
        if self._store.run_now():
            self._say("Sent to the machine.", True)
        else:
            self._say("The machine must be on, homed and idle.", False)


def _about_text(bridge):
    try:
        import linuxcnc  # noqa: PLC0415
        lcnc = getattr(linuxcnc, "version", "unknown")
    except ImportError:
        lcnc = "not installed (simulation without LinuxCNC)"
    try:
        import vtk  # noqa: PLC0415
        vtk_version = vtk.vtkVersion.GetVTKVersion()
    except ImportError:
        vtk_version = "-"
    from PySide6 import __version__ as pyside_version  # noqa: PLC0415
    from PySide6.QtCore import qVersion  # noqa: PLC0415
    ini = str(bridge.ini_path) if bridge is not None else "-"
    rows = [
        ("Lyemna Controller", APP_VERSION),
        ("Author", "Mohamed Bakhouche, Lyemna"),
        # The GPL asks an interactive program to show its license and that
        # it has no warranty.
        ("License", "GPL-2.0-or-later with the Lyemna Plugin Exception, "
                    "without any warranty (LICENSE, PLUGIN-EXCEPTION.md)"),
        ("Machine configuration", ini),
        ("LinuxCNC", lcnc),
        ("Qt / PySide6", f"{qVersion()} / {pyside_version}"),
        ("VTK", vtk_version),
        ("Python", sys.version.split()[0]),
        ("System", f"{platform.system()} {platform.release()} ({platform.machine()})"),
        ("Manual", str(DOCS_DIR)),
    ]
    return rows


class AboutPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(6)
        title = QLabel("Lyemna Controller")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 18px; font-weight: 700;")
        root.addWidget(title)
        self._rows = QLabel()
        self._rows.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._rows.setWordWrap(True)
        self._rows.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px;")
        root.addWidget(self._rows)
        site = QLabel(f'<a href="{WEBSITE}" style="color: {ACCENT};">{WEBSITE}</a>')
        site.setOpenExternalLinks(True)
        root.addWidget(site)
        note = QLabel(
            "The screen is not a safety device: the E-stop button is wired to the machine "
            "and always stops it."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {DISABLED_TEXT};")
        root.addWidget(note)
        root.addStretch(1)
        self.set_bridge(None)

    def set_bridge(self, bridge):
        from html import escape  # noqa: PLC0415
        lines = "".join(
            f"<tr><td style='padding-right:16px; color:{DISABLED_TEXT};'>{escape(k)}</td>"
            f"<td>{escape(str(v))}</td></tr>"
            for k, v in _about_text(bridge)
        )
        self._rows.setText(f"<table>{lines}</table>")


class _DocsZoom:
    """The zoom bar's target: both documents (Manual and G-code) at once."""

    def __init__(self, *docs):
        self._docs = docs

    def set_zoom(self, percent):
        for doc in self._docs:
            doc.set_zoom(percent)


class HelpPage(QTabWidget):
    # The page's Fullscreen button: the main window gives Help the whole
    # window (True) or puts the usual layout back (False).
    fullscreenToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(TAB_STYLE)
        # The selected tab is bold (TAB_STYLE) but Qt sizes tabs with the
        # normal font, so a long selected tab ("Startup G-code") brought up
        # scroll arrows that hid About. The five tabs fit the page width.
        self.setUsesScrollButtons(False)
        self.setElideMode(Qt.ElideNone)
        self.manual = DocBrowser(manual_chapters())
        gcode = DOCS_DIR / GCODE_REFERENCE
        self.gcode = DocBrowser([(chapter_title(gcode), gcode)] if gcode.is_file() else [])
        self.drawings = DrawingViewer()
        self.startup = StartupGcodePanel()
        self.about = AboutPanel()
        self.addTab(self.manual, "Manual")
        self.addTab(self.gcode, "G-code")
        self.addTab(self.drawings, "Drawings")
        self.addTab(self.startup, "Startup G-code")
        self.addTab(self.about, "About")
        self.setCornerWidget(self._build_corner(), Qt.TopRightCorner)
        self._zoom_target = None  # "text" or "drawing", set by _on_tab
        self.drawings.zoomChanged.connect(self._on_drawing_zoom)
        self.currentChanged.connect(self._on_tab)
        self._on_tab(self.currentIndex())

    def _build_corner(self):
        """Right of the tabs: one zoom slider, then Fullscreen. The slider
        is the text size on Manual and G-code (saved) and the drawing's
        zoom on Drawings (not saved: a drawing opens at Fit); it is hidden
        on the other tabs, where it would do nothing."""
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 2, 4, 2)
        row.setSpacing(8)
        self.zoom_bar = GcodeZoomBar(_DocsZoom(self.manual, self.gcode), "help", height=_CORNER_HEIGHT)
        row.addWidget(self.zoom_bar)
        self.fullscreen_btn = QToolButton()
        self.fullscreen_btn.setCheckable(True)
        self.fullscreen_btn.setFixedSize(_CORNER_HEIGHT + 4, _CORNER_HEIGHT)
        self.fullscreen_btn.setStyleSheet(TOGGLE_STYLE.replace("QPushButton", "QToolButton"))
        self.fullscreen_btn.setIconSize(QSize(16, 16))
        self.fullscreen_btn.toggled.connect(self._on_fullscreen)
        self._on_fullscreen(False, emit=False)
        row.addWidget(self.fullscreen_btn)
        return box

    def _on_tab(self, index):
        page = self.widget(index)
        self.zoom_bar.setVisible(page in (self.manual, self.gcode, self.drawings))
        target = "drawing" if page is self.drawings else "text"
        if target == self._zoom_target:
            return
        self._zoom_target = target
        if target == "drawing":
            self.zoom_bar.retarget(
                self.drawings, None, round(dv.ZOOM_MIN * 100), round(dv.ZOOM_MAX * 100),
                dv.ZOOM_SLIDER_STEP, self.drawings.zoom_percent)
            tip = "Zoom of the drawing (100% = Fit)"
        else:
            from ..gcode_editor_config import ZOOM_MAX, ZOOM_MIN, ZOOM_STEP, load_zoom  # noqa: PLC0415
            self.zoom_bar.retarget(
                _DocsZoom(self.manual, self.gcode), "help", ZOOM_MIN, ZOOM_MAX, ZOOM_STEP, load_zoom("help"))
            tip = "Text size of the manual and the G-code reference"
        for child in self.zoom_bar.findChildren(QWidget):
            child.setToolTip(tip)

    def _on_drawing_zoom(self, percent):
        if self._zoom_target == "drawing":
            self.zoom_bar.show_value(percent)

    def _on_fullscreen(self, on, emit=True):
        self.fullscreen_btn.setIcon(icon("fullscreen_exit.svg" if on else "fullscreen.svg"))
        self.fullscreen_btn.setToolTip("Exit fullscreen" if on else "Help in the whole window")
        if emit:
            self.fullscreenToggled.emit(on)

    def set_fullscreen(self, on):
        self.fullscreen_btn.setChecked(bool(on))

    def open_topic(self, chapter, heading=""):
        """The manual's `chapter` (a file name in docs/user) at `heading`:
        the problem dialog's Help button."""
        from .problem_dialog import find_heading  # noqa: PLC0415

        path = DOCS_DIR / chapter
        if not path.is_file():
            return False
        self.setCurrentWidget(self.manual)
        self.manual.open_path(path)
        return find_heading(self.manual.browser, heading) if heading else True

    def bind(self, bridge, startup_store):
        self.about.set_bridge(bridge)
        self.startup.bind(startup_store)

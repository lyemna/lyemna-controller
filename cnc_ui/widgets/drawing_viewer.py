# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Help page > Drawings: shows a part drawing (PDF, PNG, JPG, BMP, SVG)
from the drawings folder next to the ini or a USB stick, with page turning
for PDFs and Fit. The zoom itself is the slider in the Help tab bar's
corner (HelpPage), which calls set_zoom(percent) while this tab is open
and follows zoomChanged. A drag pans, with a finger too.

Files are untrusted (a USB stick): the size is capped before reading, and
images go through QImageReader with an allocation limit, so a crafted
file can't make the controller allocate gigabytes.
"""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QScroller,
    QVBoxLayout,
    QWidget,
)

from .. import file_manager as fm
from ..theme import APP_BG, BORDER, BUTTON_STYLE, DISABLED_TEXT, START_LINE_ORANGE, TEXT_COLOR, WIDE_BUTTON_PADDING

MAX_FILE_BYTES = 200 * 1024 * 1024
# Rendered page width cap (px): zooming further would only cost memory.
MAX_RENDER_WIDTH = 6000
ZOOM_STEP = 1.25
ZOOM_MIN, ZOOM_MAX = 0.25, 8.0
# The corner slider's steps on this tab (percent).
ZOOM_SLIDER_STEP = 25
_IMAGE_ALLOCATION_MB = 256


class DrawingError(ValueError):
    """A drawing that can't be shown; the message is for the operator."""


class _ImageDrawing:
    page_count = 1

    def __init__(self, path):
        QImageReader.setAllocationLimit(_IMAGE_ALLOCATION_MB)
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            raise DrawingError(f"Cannot read the image: {reader.errorString()}")
        self._image = image

    def aspect(self, _page):
        return self._image.height() / max(1, self._image.width())

    def render(self, _page, width):
        if width >= self._image.width():
            return self._image if width == self._image.width() else self._image.scaledToWidth(
                width, Qt.SmoothTransformation)
        return self._image.scaledToWidth(width, Qt.SmoothTransformation)


class _SvgDrawing:
    page_count = 1

    def __init__(self, path):
        from PySide6.QtSvg import QSvgRenderer  # noqa: PLC0415
        self._renderer = QSvgRenderer(str(path))
        if not self._renderer.isValid():
            raise DrawingError("Cannot read the SVG drawing.")
        size = self._renderer.defaultSize()
        self._size = size if size.width() > 0 and size.height() > 0 else QSize(1000, 1000)

    def aspect(self, _page):
        return self._size.height() / max(1, self._size.width())

    def render(self, page, width):
        image = QImage(width, max(1, round(width * self.aspect(page))), QImage.Format_ARGB32_Premultiplied)
        # Drawings are black lines on paper: white behind them in every theme.
        image.fill(Qt.white)
        painter = QPainter(image)
        self._renderer.render(painter)
        painter.end()
        return image


class _PdfDrawing:
    def __init__(self, path):
        try:
            from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415
        except ImportError:
            raise DrawingError(
                "PDF support is not installed on this controller "
                "(Debian: python3-pyside6.qtpdf). Images and SVG still open."
            ) from None
        self._doc = QPdfDocument()
        error = self._doc.load(str(path))
        if error != QPdfDocument.Error.None_ or self._doc.pageCount() < 1:
            if error == QPdfDocument.Error.IncorrectPassword:
                raise DrawingError("This PDF is protected by a password.")
            raise DrawingError("Cannot read the PDF.")
        self.page_count = self._doc.pageCount()

    def aspect(self, page):
        size = self._doc.pagePointSize(page)
        return size.height() / max(1.0, size.width())

    def render(self, page, width):
        image = self._doc.render(page, QSize(width, max(1, round(width * self.aspect(page)))))
        if image.isNull():
            raise DrawingError(f"Cannot draw page {page + 1}.")
        # A PDF page may be transparent: put it on paper.
        paper = QImage(image.size(), QImage.Format_RGB32)
        paper.fill(Qt.white)
        painter = QPainter(paper)
        painter.drawImage(0, 0, image)
        painter.end()
        return paper


def open_drawing(path):
    """A drawing object (page_count, aspect(page), render(page, width)),
    or DrawingError."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in fm.DRAWING_EXTENSIONS:
        raise DrawingError(f"{path.name}: not a drawing ({', '.join(fm.DRAWING_EXTENSIONS)}).")
    try:
        if not path.is_file():
            raise DrawingError(f"{path.name}: file not found.")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise DrawingError(f"{path.name}: bigger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    except OSError as exc:
        raise DrawingError(f"{path.name}: {exc.strerror or exc}") from None
    if suffix == ".pdf":
        return _PdfDrawing(path)
    if suffix == ".svg":
        return _SvgDrawing(path)
    return _ImageDrawing(path)


class DrawingViewer(QWidget):
    # The zoom in percent (100 = Fit) after the viewer changed it itself
    # (a new drawing, Fit), so the corner slider can follow.
    zoomChanged = Signal(int)
    _BUTTON_HEIGHT = 38

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drawing = None
        self._page = 0
        self._zoom = 1.0  # 1 = page width fits the view

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        top = QHBoxLayout()
        self._open_btn = self._button("Open Drawing", self.open_dialog)
        top.addWidget(self._open_btn)
        self._name = QLabel("No drawing open")
        self._name.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 700;")
        top.addWidget(self._name, stretch=1)
        root.addLayout(top)

        tools = QHBoxLayout()
        self._prev_btn = self._button("◀ Page", self.previous_page)
        self._page_label = QLabel("")
        self._page_label.setStyleSheet(f"color: {TEXT_COLOR};")
        self._page_label.setMinimumWidth(70)
        self._page_label.setAlignment(Qt.AlignCenter)
        self._next_btn = self._button("Page ▶", self.next_page)
        tools.addWidget(self._prev_btn)
        tools.addWidget(self._page_label)
        tools.addWidget(self._next_btn)
        tools.addStretch(1)
        self._fit_btn = self._button("Fit", self.fit, width=60)
        tools.addWidget(self._fit_btn)
        root.addLayout(tools)

        self._message = QLabel("")
        self._message.setWordWrap(True)
        self._message.setStyleSheet(f"color: {START_LINE_ORANGE}; font-weight: 600;")
        self._message.hide()
        root.addWidget(self._message)

        self._scroll = QScrollArea()
        self._scroll.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._scroll.setStyleSheet(f"QScrollArea {{ background: {APP_BG}; border: 1px solid {BORDER}; }}")
        self._canvas = QLabel(
            "Open a PDF, PNG, JPG, BMP or SVG drawing from the drawings folder or a USB stick."
        )
        self._canvas.setAlignment(Qt.AlignCenter)
        self._canvas.setWordWrap(True)
        self._canvas.setStyleSheet(f"color: {DISABLED_TEXT}; background: transparent; padding: 20px;")
        self._scroll.setWidget(self._canvas)
        self._scroll.setWidgetResizable(True)
        # A finger (or mouse) drag pans the page instead of selecting.
        QScroller.grabGesture(self._scroll.viewport(), QScroller.LeftMouseButtonGesture)
        root.addWidget(self._scroll, stretch=1)
        self._update_controls()

    def _button(self, text, slot, width=None):
        btn = QPushButton(text)
        btn.setStyleSheet(BUTTON_STYLE + WIDE_BUTTON_PADDING)
        btn.setFixedHeight(self._BUTTON_HEIGHT)
        if width:
            btn.setFixedWidth(width)
        btn.clicked.connect(slot)
        return btn

    # -- opening -----------------------------------------------------------

    def open_dialog(self):
        from .file_browser_dialog import FileBrowserDialog  # noqa: PLC0415
        root = fm.default_drawings_root()
        path = FileBrowserDialog.get_open_path(
            self, root, title="Open Drawing", extensions=fm.DRAWING_EXTENSIONS,
            confirm="Open", root_label="Drawings", new_files=False,
        )
        if path is not None:
            self.open_path(path)

    def open_path(self, path):
        """Show `path`; False (and the reason on the page) when it can't."""
        try:
            drawing = open_drawing(path)
        except DrawingError as exc:
            self._show_message(str(exc))
            return False
        self._drawing = drawing
        self._page = 0
        self._zoom = 1.0
        self._name.setText(Path(path).name)
        self._show_message("")
        self._render()
        self.zoomChanged.emit(self.zoom_percent)
        return True

    def _show_message(self, text):
        self._message.setText(text)
        self._message.setVisible(bool(text))

    # -- pages and zoom ----------------------------------------------------

    @property
    def page(self):
        return self._page

    @property
    def zoom(self):
        return self._zoom

    def next_page(self):
        if self._drawing is not None and self._page + 1 < self._drawing.page_count:
            self._page += 1
            self._render()
            self._scroll.verticalScrollBar().setValue(0)

    def previous_page(self):
        if self._drawing is not None and self._page > 0:
            self._page -= 1
            self._render()
            self._scroll.verticalScrollBar().setValue(0)

    @property
    def zoom_percent(self):
        return round(self._zoom * 100)

    def set_zoom(self, percent):
        """The corner slider: percent of Fit (25 to 800)."""
        self._set_zoom(percent / 100.0)

    def zoom_in(self):
        self._set_zoom(self._zoom * ZOOM_STEP)
        self.zoomChanged.emit(self.zoom_percent)

    def zoom_out(self):
        self._set_zoom(self._zoom / ZOOM_STEP)
        self.zoomChanged.emit(self.zoom_percent)

    def fit(self):
        self._set_zoom(1.0)
        self.zoomChanged.emit(self.zoom_percent)

    def _set_zoom(self, zoom):
        zoom = min(ZOOM_MAX, max(ZOOM_MIN, zoom))
        if abs(zoom - self._zoom) > 1e-9:
            self._zoom = zoom
            self._render()

    def _render(self):
        if self._drawing is None:
            self._update_controls()
            return
        fit_width = max(200, self._scroll.viewport().width() - 4)
        width = min(MAX_RENDER_WIDTH, max(50, round(fit_width * self._zoom)))
        try:
            image = self._drawing.render(self._page, width)
        except DrawingError as exc:
            self._show_message(str(exc))
            return
        self._scroll.setWidgetResizable(False)
        self._canvas.setStyleSheet("background: transparent;")
        self._canvas.setPixmap(QPixmap.fromImage(image))
        self._canvas.resize(image.size())
        self._update_controls()

    def _update_controls(self):
        has = self._drawing is not None
        pages = self._drawing.page_count if has else 0
        self._prev_btn.setEnabled(has and self._page > 0)
        self._next_btn.setEnabled(has and self._page + 1 < pages)
        self._page_label.setText(f"{self._page + 1} / {pages}" if has else "")
        self._fit_btn.setEnabled(has)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # "Fit" follows the view's width (the page column can change size).
        if self._drawing is not None and abs(self._zoom - 1.0) < 1e-9:
            self._render()

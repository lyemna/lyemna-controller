# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""HAL section › Examples… (Developer mode): the HAL examples
(examples/hal/<name>/, cnc_ui/hal_examples.py) with each one's summary and
drawings. Open shows it as nodes; Load into running HAL adds it to the
running HAL. The page does both: after exec(), `action` is "open" or
"load" and `chosen` the example."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..theme import ACCENT, APP_BG, BORDER, STATUS_HIGH, TEXT_COLOR, TEXT_MUTED, TOGGLE_STYLE, scrollbar_style
from .message_dialog import FramelessDialog, dialog_button, title_label

_LIST_STYLE = (
    f"QListWidget {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    " border-radius: 4px; font-size: 13px; outline: 0; }"
    "QListWidget::item { min-height: 40px; padding: 0 6px; }"
    f"QListWidget::item:selected {{ background-color: {ACCENT}; color: {TEXT_COLOR}; }}"
) + scrollbar_style()
_PICTURE_W = 520
_PICTURE_H = 250


def _svg_pixmap(path, width):
    """An SVG drawn at `width` on white (drawings are made for paper, as
    in Help › Drawings), or None when it can't be read."""
    from PySide6.QtSvg import QSvgRenderer  # noqa: PLC0415
    renderer = QSvgRenderer(str(path))
    if not renderer.isValid():
        return None
    size = renderer.defaultSize()
    if size.width() <= 0 or size.height() <= 0:
        return None
    height = max(1, round(width * size.height() / size.width()))
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.white)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter)
    painter.end()
    return QPixmap.fromImage(image)


class HalExamplesDialog(FramelessDialog):
    """`examples`: hal_examples.list_examples(); `problem(example)`: why it
    can't be loaded now (None: it can); `loaded(example)`: the ini loads
    it at start."""

    def __init__(self, parent, examples, problem, loaded):
        super().__init__(parent, "HAL examples")
        self.action = None
        self.chosen = None
        self._examples = list(examples)
        self._problem = problem
        self._loaded = loaded
        self._picture_kind = "wiring"

        layout = self.panel_layout
        layout.addWidget(title_label("HAL examples"))
        hint = QLabel("Open shows an example as nodes. Load into running HAL adds it to the HAL running "
                      "now, until LinuxCNC stops (examples/hal/README.md).")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")
        layout.addWidget(hint)

        body = QHBoxLayout()
        body.setSpacing(12)
        self._list = QListWidget()
        self._list.setStyleSheet(_LIST_STYLE)
        self._list.setFixedSize(280, 470)
        for example in self._examples:
            item = QListWidgetItem(example.name + ("   (loaded)" if loaded(example) else ""))
            item.setToolTip(example.title)
            self._list.addItem(item)
        self._list.currentRowChanged.connect(self._show)
        body.addWidget(self._list)

        right = QVBoxLayout()
        right.setSpacing(6)
        self._title = QLabel("")
        self._title.setWordWrap(True)
        self._title.setFixedWidth(_PICTURE_W)
        self._title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700; background: transparent;")
        right.addWidget(self._title)
        self._summary = QLabel("")
        self._summary.setWordWrap(True)
        self._summary.setFixedWidth(_PICTURE_W)
        self._summary.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        right.addWidget(self._summary)
        pick = QHBoxLayout()
        pick.setSpacing(6)
        group = QButtonGroup(self)
        group.setExclusive(True)
        self._pick = {}
        for kind, label in (("wiring", "Wiring"), ("graph", "Nodes")):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 4px 12px; }")
            button.setMinimumSize(90, 34)
            button.clicked.connect(lambda _c=False, k=kind: self._set_picture(k))
            group.addButton(button)
            pick.addWidget(button)
            self._pick[kind] = button
        pick.addStretch(1)
        right.addLayout(pick)
        self._picture = QLabel("")
        self._picture.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._picture.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")
        scroll = QScrollArea()
        scroll.setWidget(self._picture)
        scroll.setWidgetResizable(True)
        scroll.setFixedSize(_PICTURE_W + 16, _PICTURE_H)
        scroll.setStyleSheet(f"QScrollArea {{ border: 1px solid {BORDER}; background: {APP_BG}; }}"
                             + scrollbar_style())
        right.addWidget(scroll)
        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setFixedWidth(_PICTURE_W)
        right.addWidget(self._status)
        right.addStretch(1)
        holder = QWidget()
        holder.setLayout(right)
        # Room for the longest summary (4 lines), the picture and a
        # 3-line status, so nothing is drawn over the picture.
        holder.setFixedHeight(470)
        body.addWidget(holder)
        layout.addLayout(body)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        close = dialog_button("Close", "reject")
        close.clicked.connect(self.reject)
        self._open_btn = dialog_button("Open", "accept")
        self._open_btn.clicked.connect(lambda: self._finish("open"))
        self._load_btn = dialog_button("Load into running HAL", "accept")
        self._load_btn.clicked.connect(lambda: self._finish("load"))
        for button in (close, self._open_btn, self._load_btn):
            row.addWidget(button)
        layout.addLayout(row)

        if self._examples:
            self._list.setCurrentRow(0)
        else:
            self._title.setText("No examples found")
            self._summary.setText("The examples/hal folder next to the controller is empty or missing.")
            self._open_btn.setEnabled(False)
            self._load_btn.setEnabled(False)

    def _current(self):
        row = self._list.currentRow()
        return self._examples[row] if 0 <= row < len(self._examples) else None

    def _show(self, _row):
        example = self._current()
        if example is None:
            return
        self._title.setText(example.title)
        self._summary.setText(example.summary or example.name)
        # A software-only example has no wiring: show its nodes.
        self._pick["wiring"].setEnabled(example.wiring is not None)
        if example.wiring is None and self._picture_kind == "wiring":
            self._picture_kind = "graph"
        self._set_picture(self._picture_kind if example.wiring is not None else "graph", keep=True)
        problem = self._problem(example)
        if self._loaded(example):
            text, colour = "Loaded at start: the ini names it, it is in the running HAL.", TEXT_MUTED
        elif problem:
            text, colour = problem, STATUS_HIGH
        else:
            text, colour = "Can be loaded into the running HAL.", TEXT_MUTED
        self._status.setText(text)
        self._status.setStyleSheet(f"color: {colour}; background: transparent;")
        self._load_btn.setEnabled(problem is None)

    def _set_picture(self, kind, keep=False):
        if not keep:
            self._picture_kind = kind
        self._pick[kind].setChecked(True)
        example = self._current()
        path = None if example is None else (example.wiring if kind == "wiring" else example.graph)
        pixmap = _svg_pixmap(path, _PICTURE_W) if path is not None else None
        if pixmap is None:
            self._picture.setPixmap(QPixmap())
            self._picture.setText("No drawing.")
        else:
            self._picture.setText("")
            self._picture.setPixmap(pixmap)

    def _finish(self, action):
        self.chosen = self._current()
        if self.chosen is None:
            return
        self.action = action
        self.accept()
